/* libromtest -- headless binjgb C shared library for automated ROM testing.
 *
 * Exposes a small, game-agnostic C ABI for Python ctypes drivers:
 *   - lifecycle, cartridge SRAM load/save/read/write
 *   - frame stepping with invalid-opcode and VBlank/spinlock lockup detection
 *   - raw memory & register inspection
 *   - zero-dependency PNG screenshots, memory watchpoints, and ring-buffer traces
 */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "emulator-debug.h"

#define EMU_OK 0
#define EMU_INVALID_OPCODE 1
#define EMU_LOCKUP 2

#define DEFAULT_LOCKUP_FRAMES 150
#define DEFAULT_TRACE_CAP (1u << 20)
#define MAX_WATCH_HITS 4096

/* Button bitmask for emu_set_buttons(). */
#define EMU_BTN_A      0x01u
#define EMU_BTN_B      0x02u
#define EMU_BTN_SELECT 0x04u
#define EMU_BTN_START  0x08u
#define EMU_BTN_RIGHT  0x10u
#define EMU_BTN_LEFT   0x20u
#define EMU_BTN_UP     0x40u
#define EMU_BTN_DOWN   0x80u

typedef struct EmuRegs {
  uint8_t a, f, b, c, d, e, h, l;
  uint8_t bank;
  uint8_t _pad;
  uint16_t sp;
  uint16_t pc;
  uint64_t ticks;
} EmuRegs;

typedef struct EmuTraceEntry {
  uint16_t pc;
  uint16_t sp;
  uint8_t bank;
  uint8_t _pad[3];
} EmuTraceEntry;

typedef struct EmuWatchHit {
  uint64_t ticks;
  uint32_t old_val;
  uint32_t new_val;
  uint16_t pc;
  uint16_t addr;
  uint8_t bank;
  uint8_t _pad[3];
} EmuWatchHit;

typedef struct EmuCtx {
  Emulator* emu;
  JoypadButtons buttons;

  /* Lockup tracking */
  uint16_t last_pc;
  int pc_frozen;
  int lockup_frames;

  /* Watchpoint (tracks 4 bytes starting at watch_addr when enabled) */
  int watch_enabled;
  uint16_t watch_addr;
  uint32_t watch_val;
  EmuWatchHit* watch_hits;
  size_t watch_hit_count;
  size_t watch_hit_cap;

  /* Instruction ring-buffer trace (allocated lazily) */
  int trace_enabled;
  uint64_t trace_from;
  EmuTraceEntry* trace_buf;
  size_t trace_cap;
  size_t trace_total;
} EmuCtx;

static void joyp_cb(JoypadButtons* joyp, void* user) {
  EmuCtx* ctx = (EmuCtx*)user;
  *joyp = ctx->buttons;
}

static uint8_t rd8(Emulator* e, uint16_t addr) {
  return emulator_read_u8_raw(e, addr);
}

static uint16_t rd16(Emulator* e, uint16_t addr) {
  return (uint16_t)rd8(e, addr) | ((uint16_t)rd8(e, (uint16_t)(addr + 1)) << 8);
}

static uint32_t rd32(Emulator* e, uint16_t addr) {
  return (uint32_t)rd16(e, addr) | ((uint32_t)rd16(e, (uint16_t)(addr + 2)) << 16);
}

static uint8_t current_rom_bank(Emulator* e, uint16_t pc) {
  int bank = emulator_get_rom_bank(e, pc < 0x8000 ? pc : 0x4000);
  return bank >= 0 ? (uint8_t)(bank & 0xff) : 0;
}

/* --- PNG writer (stored-deflate, zero external dependencies) ------------- */

static uint32_t s_crc_table[256];
static int s_crc_ready = 0;

static void ensure_crc_table(void) {
  if (s_crc_ready) return;
  for (uint32_t n = 0; n < 256; n++) {
    uint32_t c = n;
    for (uint32_t k = 0; k < 8; k++) {
      c = (c & 1u) ? (0xedb88320u ^ (c >> 1)) : (c >> 1);
    }
    s_crc_table[n] = c;
  }
  s_crc_ready = 1;
}

static uint32_t crc32_buf(const uint8_t* p, size_t n, uint32_t c) {
  for (size_t i = 0; i < n; i++) {
    c = s_crc_table[(c ^ p[i]) & 0xffu] ^ (c >> 8);
  }
  return c;
}

static void put_be32(FILE* f, uint32_t v) {
  fputc((int)((v >> 24) & 0xff), f);
  fputc((int)((v >> 16) & 0xff), f);
  fputc((int)((v >> 8) & 0xff), f);
  fputc((int)(v & 0xff), f);
}

static void write_png_chunk(FILE* f, const char* tag, const uint8_t* data,
                            size_t n) {
  put_be32(f, (uint32_t)n);
  uint32_t c = crc32_buf((const uint8_t*)tag, 4, 0xffffffffu);
  if (n > 0) c = crc32_buf(data, n, c);
  fwrite(tag, 1, 4, f);
  if (n > 0) fwrite(data, 1, n, f);
  put_be32(f, c ^ 0xffffffffu);
}

/* --- Lifecycle ----------------------------------------------------------- */

EmuCtx* emu_new(const char* rom_path) {
  if (!rom_path) return NULL;
  ensure_crc_table();

  EmuCtx* ctx = (EmuCtx*)calloc(1, sizeof(EmuCtx));
  if (!ctx) return NULL;

  FileData rom;
  memset(&rom, 0, sizeof(rom));
  if (!SUCCESS(file_read(rom_path, &rom))) {
    free(ctx);
    return NULL;
  }

  EmulatorInit init;
  memset(&init, 0, sizeof(init));
  init.rom = rom;
  init.audio_frequency = 44100;
  init.audio_frames = 2048;

  /* emulator_new takes ownership of init.rom and emulator_delete frees it. */
  ctx->emu = emulator_new(&init);
  if (!ctx->emu) {
    file_data_delete(&rom);
    free(ctx);
    return NULL;
  }

  emulator_set_rom_usage_enabled(FALSE);
  emulator_set_joypad_callback(ctx->emu, joyp_cb, ctx);
  ctx->lockup_frames = DEFAULT_LOCKUP_FRAMES;
  return ctx;
}

void emu_free(EmuCtx* ctx) {
  if (!ctx) return;
  if (ctx->emu) emulator_delete(ctx->emu);
  free(ctx->trace_buf);
  free(ctx->watch_hits);
  free(ctx);
}

/* --- Cartridge SRAM ------------------------------------------------------ */

size_t emu_sram_size(EmuCtx* ctx) {
  if (!ctx || !ctx->emu) return 0;
  FileData fd;
  memset(&fd, 0, sizeof(fd));
  emulator_init_ext_ram_file_data(ctx->emu, &fd);
  size_t sz = fd.size;
  file_data_delete(&fd);
  return sz;
}

int emu_load_sram(EmuCtx* ctx, const char* path) {
  if (!ctx || !ctx->emu || !path) return -1;
  return SUCCESS(emulator_read_ext_ram_from_file(ctx->emu, path)) ? 0 : -1;
}

int emu_save_sram(EmuCtx* ctx, const char* path) {
  if (!ctx || !ctx->emu || !path) return -1;
  return SUCCESS(emulator_write_ext_ram_to_file(ctx->emu, path)) ? 0 : -1;
}

int emu_read_sram(EmuCtx* ctx, uint8_t* buf, size_t len) {
  if (!ctx || !ctx->emu || !buf) return -1;
  FileData fd;
  memset(&fd, 0, sizeof(fd));
  emulator_init_ext_ram_file_data(ctx->emu, &fd);
  if (fd.size == 0) {
    file_data_delete(&fd);
    return 0;
  }
  if (len < fd.size) {
    file_data_delete(&fd);
    return -1;
  }
  Result r = emulator_write_ext_ram(ctx->emu, &fd);
  if (!SUCCESS(r)) {
    file_data_delete(&fd);
    return -1;
  }
  memcpy(buf, fd.data, fd.size);
  int copied = (int)fd.size;
  file_data_delete(&fd);
  return copied;
}

int emu_write_sram(EmuCtx* ctx, const uint8_t* buf, size_t len) {
  if (!ctx || !ctx->emu || !buf) return -1;
  FileData fd;
  fd.data = (uint8_t*)buf;
  fd.size = len;
  return SUCCESS(emulator_read_ext_ram(ctx->emu, &fd)) ? 0 : -1;
}

/* --- Execution & input --------------------------------------------------- */

void emu_set_buttons(EmuCtx* ctx, uint8_t mask) {
  if (!ctx) return;
  ctx->buttons.A      = (mask & EMU_BTN_A)      ? TRUE : FALSE;
  ctx->buttons.B      = (mask & EMU_BTN_B)      ? TRUE : FALSE;
  ctx->buttons.select = (mask & EMU_BTN_SELECT) ? TRUE : FALSE;
  ctx->buttons.start  = (mask & EMU_BTN_START)  ? TRUE : FALSE;
  ctx->buttons.right  = (mask & EMU_BTN_RIGHT)  ? TRUE : FALSE;
  ctx->buttons.left   = (mask & EMU_BTN_LEFT)   ? TRUE : FALSE;
  ctx->buttons.up     = (mask & EMU_BTN_UP)     ? TRUE : FALSE;
  ctx->buttons.down   = (mask & EMU_BTN_DOWN)   ? TRUE : FALSE;
}

void emu_set_lockup_frames(EmuCtx* ctx, int frames) {
  if (!ctx) return;
  ctx->lockup_frames = frames;
  ctx->pc_frozen = 0;
}

uint64_t emu_get_ticks(EmuCtx* ctx) {
  if (!ctx || !ctx->emu) return 0;
  return (uint64_t)emulator_get_ticks(ctx->emu);
}

uint32_t emu_get_ppu_frame(EmuCtx* ctx) {
  if (!ctx || !ctx->emu) return 0;
  return emulator_get_ppu_frame(ctx->emu);
}

static int run_chunk(Emulator* e, Ticks target, EmulatorEvent* ev,
                     int* pc_moved_in_frame) {
  while (emulator_get_ticks(e) < target) {
    EmulatorEvent part = emulator_run_until(e, target);
    *ev |= part;
    if (part & EMULATOR_EVENT_INVALID_OPCODE) return 0;
    if (part & EMULATOR_EVENT_NEW_FRAME) {
      uint16_t pre_pc = emulator_get_registers(e).PC;
      Ticks wake_until = emulator_get_ticks(e) + 64;
      if (wake_until > target) wake_until = target;
      while (emulator_get_ticks(e) < wake_until) {
        EmulatorEvent wpart = emulator_run_until(e, wake_until);
        *ev |= wpart;
        if (wpart & EMULATOR_EVENT_INVALID_OPCODE) return 0;
      }
      if (emulator_get_registers(e).PC != pre_pc) {
        *pc_moved_in_frame = 1;
      }
    }
  }
  return 1;
}

static int ly_dist_midscreen(uint8_t ly) {
  int d = (int)ly - 72;
  return d < 0 ? -d : d;
}

static int step_one_frame(EmuCtx* ctx) {
  Emulator* e = ctx->emu;
  Ticks start = emulator_get_ticks(e);
  Ticks mid = start + PPU_FRAME_TICKS / 2;
  Ticks until = start + PPU_FRAME_TICKS;
  EmulatorEvent ev = 0;
  int pc_moved_in_frame = 0;
  uint16_t start_pc = emulator_get_registers(e).PC;
  uint16_t mid_pc = start_pc;
  uint8_t mid_ly = rd8(e, 0xFF44);

  int single_step =
      ctx->watch_enabled ||
      (ctx->trace_enabled && emulator_get_ticks(e) >= ctx->trace_from);

  if (single_step) {
    int sampled_mid = 0;
    while (emulator_get_ticks(e) < until) {
      Registers r = emulator_get_registers(e);
      if (r.PC != start_pc) pc_moved_in_frame = 1;
      if (!sampled_mid && emulator_get_ticks(e) >= mid) {
        mid_pc = r.PC;
        mid_ly = rd8(e, 0xFF44);
        sampled_mid = 1;
      }
      uint8_t bank = current_rom_bank(e, r.PC);

      if (ctx->trace_enabled && ctx->trace_buf &&
          emulator_get_ticks(e) >= ctx->trace_from) {
        size_t k = ctx->trace_total++ % ctx->trace_cap;
        ctx->trace_buf[k].pc = r.PC;
        ctx->trace_buf[k].sp = r.SP;
        ctx->trace_buf[k].bank = bank;
      }

      ev |= emulator_run_until(e, emulator_get_ticks(e) + 1);

      if (ctx->watch_enabled) {
        uint32_t now = rd32(e, ctx->watch_addr);
        if (now != ctx->watch_val) {
          if (ctx->watch_hits && ctx->watch_hit_count < ctx->watch_hit_cap) {
            EmuWatchHit* h = &ctx->watch_hits[ctx->watch_hit_count++];
            h->ticks = (uint64_t)emulator_get_ticks(e);
            h->old_val = ctx->watch_val;
            h->new_val = now;
            h->pc = r.PC;
            h->addr = ctx->watch_addr;
            h->bank = bank;
          }
          ctx->watch_val = now;
        }
      }

      if (ev & EMULATOR_EVENT_INVALID_OPCODE) break;
    }
  } else {
    if (run_chunk(e, mid, &ev, &pc_moved_in_frame)) {
      mid_pc = emulator_get_registers(e).PC;
      mid_ly = rd8(e, 0xFF44);
      run_chunk(e, until, &ev, &pc_moved_in_frame);
    }
  }

  if (ev & EMULATOR_EVENT_INVALID_OPCODE) return EMU_INVALID_OPCODE;

  if (ctx->lockup_frames > 0) {
    Registers r = emulator_get_registers(e);
    uint8_t end_ly = rd8(e, 0xFF44);
    /* Pick the sample closest to mid-screen (LY=72) to stay clear of VBlank/OAM DMA. */
    uint16_t sample_pc =
        ly_dist_midscreen(mid_ly) <= ly_dist_midscreen(end_ly) ? mid_pc : r.PC;
    /* While halted in binjgb, PC points one byte past the 0x76 HALT opcode. */
    int is_halted = (rd8(e, (uint16_t)(sample_pc - 1)) == 0x76);
    if (sample_pc == ctx->last_pc && (!is_halted || !pc_moved_in_frame)) {
      if (++ctx->pc_frozen >= ctx->lockup_frames) return EMU_LOCKUP;
    } else {
      ctx->pc_frozen = 0;
      ctx->last_pc = sample_pc;
    }
  }

  return EMU_OK;
}

int emu_step_frames(EmuCtx* ctx, int n, uint64_t* out_ticks) {
  if (!ctx || !ctx->emu) return -1;
  int rc = EMU_OK;
  for (int i = 0; i < n; i++) {
    rc = step_one_frame(ctx);
    if (rc != EMU_OK) break;
  }
  if (out_ticks) *out_ticks = (uint64_t)emulator_get_ticks(ctx->emu);
  return rc;
}

/* --- Memory & registers -------------------------------------------------- */

uint8_t emu_read_u8(EmuCtx* ctx, uint16_t addr) {
  if (!ctx || !ctx->emu) return 0;
  return emulator_read_u8_raw(ctx->emu, addr);
}

void emu_write_u8(EmuCtx* ctx, uint16_t addr, uint8_t val) {
  if (!ctx || !ctx->emu) return;
  emulator_write_u8_raw(ctx->emu, addr, val);
}

void emu_read_block(EmuCtx* ctx, uint16_t addr, uint8_t* out, size_t len) {
  if (!ctx || !ctx->emu || !out) return;
  for (size_t i = 0; i < len; i++) {
    out[i] = emulator_read_u8_raw(ctx->emu, (uint16_t)(addr + i));
  }
}

void emu_write_block(EmuCtx* ctx, uint16_t addr, const uint8_t* data,
                     size_t len) {
  if (!ctx || !ctx->emu || !data) return;
  for (size_t i = 0; i < len; i++) {
    emulator_write_u8_raw(ctx->emu, (uint16_t)(addr + i), data[i]);
  }
}

int emu_get_rom_bank(EmuCtx* ctx, uint16_t addr) {
  if (!ctx || !ctx->emu) return -1;
  return emulator_get_rom_bank(ctx->emu, addr);
}

void emu_get_regs(EmuCtx* ctx, EmuRegs* out) {
  if (!ctx || !ctx->emu || !out) return;
  Registers r = emulator_get_registers(ctx->emu);
  out->a = r.A;
  out->f = (uint8_t)((r.F.Z ? 0x80 : 0) | (r.F.N ? 0x40 : 0) |
                     (r.F.H ? 0x20 : 0) | (r.F.C ? 0x10 : 0));
  out->b = r.B;
  out->c = r.C;
  out->d = r.D;
  out->e = r.E;
  out->h = r.H;
  out->l = r.L;
  out->sp = r.SP;
  out->pc = r.PC;
  out->bank = current_rom_bank(ctx->emu, r.PC);
  out->_pad = 0;
  out->ticks = (uint64_t)emulator_get_ticks(ctx->emu);
}

/* --- Diagnostics: PNG, watchpoints, tracing ------------------------------ */

int emu_read_framebuffer(EmuCtx* ctx, uint8_t* out_rgb, size_t len) {
  const size_t need = (size_t)SCREEN_WIDTH * SCREEN_HEIGHT * 3;
  if (!ctx || !ctx->emu || !out_rgb || len < need) return -1;
  FrameBuffer* fb = emulator_get_frame_buffer(ctx->emu);
  size_t o = 0;
  for (int i = 0; i < SCREEN_WIDTH * SCREEN_HEIGHT; i++) {
    RGBA p = (*fb)[i];
    out_rgb[o++] = (uint8_t)(p & 0xffu);
    out_rgb[o++] = (uint8_t)((p >> 8) & 0xffu);
    out_rgb[o++] = (uint8_t)((p >> 16) & 0xffu);
  }
  return (int)need;
}

int emu_save_png(EmuCtx* ctx, const char* path) {
  if (!ctx || !ctx->emu || !path) return -1;
  FrameBuffer* fb = emulator_get_frame_buffer(ctx->emu);
  size_t raw_n = (size_t)SCREEN_HEIGHT * (1 + SCREEN_WIDTH * 3);
  uint8_t* raw = (uint8_t*)malloc(raw_n);
  if (!raw) return -1;

  size_t o = 0;
  for (int y = 0; y < SCREEN_HEIGHT; y++) {
    raw[o++] = 0; /* filter type: None */
    for (int x = 0; x < SCREEN_WIDTH; x++) {
      RGBA p = (*fb)[y * SCREEN_WIDTH + x];
      raw[o++] = (uint8_t)(p & 0xffu);
      raw[o++] = (uint8_t)((p >> 8) & 0xffu);
      raw[o++] = (uint8_t)((p >> 16) & 0xffu);
    }
  }

  uint32_t a = 1, b = 0;
  for (size_t i = 0; i < raw_n; i++) {
    a = (a + raw[i]) % 65521u;
    b = (b + a) % 65521u;
  }

  size_t idat_cap = raw_n + (raw_n / 65535u + 1) * 5u + 32u;
  uint8_t* idat = (uint8_t*)malloc(idat_cap);
  if (!idat) {
    free(raw);
    return -1;
  }

  size_t n = 0;
  idat[n++] = 0x78;
  idat[n++] = 0x01;
  for (size_t i = 0; i < raw_n;) {
    size_t len = raw_n - i > 65535u ? 65535u : raw_n - i;
    idat[n++] = (i + len >= raw_n) ? 1 : 0;
    idat[n++] = (uint8_t)(len & 0xffu);
    idat[n++] = (uint8_t)((len >> 8) & 0xffu);
    idat[n++] = (uint8_t)(~len & 0xffu);
    idat[n++] = (uint8_t)((~len >> 8) & 0xffu);
    memcpy(idat + n, raw + i, len);
    n += len;
    i += len;
  }
  idat[n++] = (uint8_t)((b >> 8) & 0xffu);
  idat[n++] = (uint8_t)(b & 0xffu);
  idat[n++] = (uint8_t)((a >> 8) & 0xffu);
  idat[n++] = (uint8_t)(a & 0xffu);

  FILE* f = fopen(path, "wb");
  if (!f) {
    free(raw);
    free(idat);
    return -1;
  }
  static const uint8_t sig[8] = {0x89, 'P', 'N', 'G', '\r', '\n', 0x1a, '\n'};
  fwrite(sig, 1, 8, f);
  uint8_t ihdr[13] = {
      0, 0, (uint8_t)(SCREEN_WIDTH >> 8), (uint8_t)(SCREEN_WIDTH & 0xff),
      0, 0, (uint8_t)(SCREEN_HEIGHT >> 8), (uint8_t)(SCREEN_HEIGHT & 0xff),
      8, 2, 0, 0, 0};
  write_png_chunk(f, "IHDR", ihdr, sizeof(ihdr));
  write_png_chunk(f, "IDAT", idat, n);
  write_png_chunk(f, "IEND", NULL, 0);
  int err = ferror(f);
  fclose(f);
  free(raw);
  free(idat);
  return err ? -1 : 0;
}

int emu_set_watch(EmuCtx* ctx, uint16_t addr) {
  if (!ctx || !ctx->emu) return -1;
  if (!ctx->watch_hits) {
    ctx->watch_hits = (EmuWatchHit*)calloc(MAX_WATCH_HITS, sizeof(EmuWatchHit));
    if (!ctx->watch_hits) return -1;
    ctx->watch_hit_cap = MAX_WATCH_HITS;
  }
  ctx->watch_enabled = 1;
  ctx->watch_addr = addr;
  ctx->watch_val = rd32(ctx->emu, addr);
  ctx->watch_hit_count = 0;
  return 0;
}

void emu_clear_watch(EmuCtx* ctx) {
  if (!ctx) return;
  ctx->watch_enabled = 0;
}

size_t emu_get_watch_hits(EmuCtx* ctx, EmuWatchHit* out, size_t max_hits) {
  if (!ctx) return 0;
  if (!out || max_hits == 0) return ctx->watch_hit_count;
  size_t n = ctx->watch_hit_count < max_hits ? ctx->watch_hit_count : max_hits;
  memcpy(out, ctx->watch_hits, n * sizeof(EmuWatchHit));
  return n;
}

int emu_enable_trace(EmuCtx* ctx, uint64_t from_tick) {
  if (!ctx) return -1;
  if (!ctx->trace_buf) {
    ctx->trace_buf =
        (EmuTraceEntry*)malloc(DEFAULT_TRACE_CAP * sizeof(EmuTraceEntry));
    if (!ctx->trace_buf) return -1;
    ctx->trace_cap = DEFAULT_TRACE_CAP;
  }
  ctx->trace_enabled = 1;
  ctx->trace_from = from_tick;
  ctx->trace_total = 0;
  return 0;
}

void emu_disable_trace(EmuCtx* ctx) {
  if (!ctx) return;
  ctx->trace_enabled = 0;
}

size_t emu_get_trace_count(EmuCtx* ctx) {
  if (!ctx || !ctx->trace_buf) return 0;
  return ctx->trace_total < ctx->trace_cap ? ctx->trace_total : ctx->trace_cap;
}

size_t emu_read_trace(EmuCtx* ctx, EmuTraceEntry* out, size_t max_entries) {
  if (!ctx || !ctx->trace_buf || !out || max_entries == 0) return 0;
  size_t avail = emu_get_trace_count(ctx);
  size_t count = avail < max_entries ? avail : max_entries;
  /* Return the most recent `count` entries in chronological order. */
  size_t start_total = ctx->trace_total - count;
  for (size_t i = 0; i < count; i++) {
    out[i] = ctx->trace_buf[(start_total + i) % ctx->trace_cap];
  }
  return count;
}

int emu_dump_trace(EmuCtx* ctx, const char* out_path) {
  if (!ctx || !out_path) return -1;
  FILE* f = fopen(out_path, "w");
  if (!f) return -1;
  size_t avail = emu_get_trace_count(ctx);
  if (avail > 0) {
    size_t start =
        ctx->trace_total < ctx->trace_cap ? 0 : ctx->trace_total % ctx->trace_cap;
    for (size_t i = 0; i < avail; i++) {
      EmuTraceEntry* e = &ctx->trace_buf[(start + i) % ctx->trace_cap];
      fprintf(f, "%02X:%04X sp=%04X\n", e->bank, e->pc, e->sp);
    }
  }
  int err = ferror(f);
  fclose(f);
  return err ? -1 : 0;
}
