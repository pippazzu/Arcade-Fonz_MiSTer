// SPDX-License-Identifier: GPL-3.0-or-later
// Direct Video: does MiSTer know where the picture is?
//
// On Direct Video, Main_MiSTer tells a scaler the picture's first sample, its
// width in pixels and the samples a pixel lasts (video.cpp, spd_config_update).
// This reads the same numbers back with command 0x23 and compares them with
// the picture on the VGA pins, before and after "CRT picture" is changed.
//
// Usage: vl_shell <direct video> <squeeze first> <scandoubler fx> <clocks into the picture>
#include "Vvl_shell.h"
#include <cstdio>
#include <cstdlib>
double sc_time_stamp() { return 0; }
static Vvl_shell *t;
static const long long FRAME = 947952;
static int bad = 0;

// The picture on the pins, over the last whole frame
struct Pic { int first, samples, pixels, gap_min, gap_max, lines, uneven; };
static Pic cur, last;
static int vs, hs, de, since_hs, since_ce, line_first, line_samples, line_pixels;
static long long now, frame_start, frame_len;

static void tick() {
	t->clk = 0; t->eval(); t->clk = 1; t->eval(); now++;
	since_hs++; since_ce++;
	if (hs && !t->VGA_HS) since_hs = 0;
	if (t->VGA_DE && !de) { line_first = since_hs; line_samples = line_pixels = 0; }
	if (t->VGA_DE) line_samples++;
	if (t->CE_PIXEL) {
		if (t->VGA_DE && de) {
			line_pixels++;
			if (since_ce < cur.gap_min) cur.gap_min = since_ce;
			if (since_ce > cur.gap_max) cur.gap_max = since_ce;
		}
		since_ce = 0;
	}
	if (!t->VGA_DE && de) {
		if (cur.lines && (cur.first != line_first || cur.samples != line_samples)) cur.uneven++;
		cur.first = line_first; cur.samples = line_samples; cur.pixels = line_pixels; cur.lines++;
	}
	if (vs && !t->VGA_VS) {
		frame_len = now - frame_start; frame_start = now;
		last = cur; cur = Pic{0, 0, 0, 999, 0, 0, 0};
	}
	vs = t->VGA_VS; hs = t->VGA_HS; de = t->VGA_DE;
}
static void run(long long n) { while (n--) tick(); }
static int word(int w) { t->io_din = w; t->io_strobe = 1; tick(); t->io_strobe = 0; tick(); return t->io_dout; }
static void option(int fx, int squeeze) {
	t->io_enable = 1; word(0x1e); word(fx << 3); word(squeeze << 8);
	for (int i = 0; i < 6; i++) word(0);
	t->io_enable = 0; run(4);
}
static int measured(int i) {
	int v = 0; t->io_enable = 1; word(0x23); while (i--) v = word(0); t->io_enable = 0; run(4); return v & 0xffff;
}
static void look(const char *when, int dv) {
	int width = measured(2), height = measured(4), rep = measured(16), first = measured(17);
	bool ok = width * rep == last.samples && first == last.first && height == last.lines
		&& last.gap_min == rep && last.gap_max == rep && !last.uneven && frame_len == FRAME;
	// Without Direct Video nothing reads the samples a pixel
	if (!dv) ok = width == last.pixels + 1 || width == last.pixels;
	bad += !ok;
	printf("  %s %s: told %d x %d, %d samples a pixel = %d from %d; picture %d from %d, %d lines, pixels of %d-%d, frame %lld\n",
		ok ? "ok  " : "FAIL", when, width, height, rep, width * rep, first,
		last.samples, last.first, last.lines, last.gap_min, last.gap_max, frame_len);
}
int main(int c, char **v) {
	if (c < 5) return 2;
	int dv = atoi(v[1]), squeeze = atoi(v[2]), fx = atoi(v[3]); long long phase = atoll(v[4]);
	t = new Vvl_shell;
	run(1000);
	t->io_enable = 1; word(0x01); word(dv << 10); t->io_enable = 0; run(4);
	option(fx, squeeze);
	run(20 * FRAME);
	look("before", dv);
	int count = measured(1) & 0xff;
	long long f = frame_start;
	while (frame_start == f) tick();
	run(phase);
	option(fx, !squeeze);
	run(20 * FRAME);
	look("after ", dv);
	int next = measured(1) & 0xff;
	if (dv && next != ((count + 1) & 0xff)) { bad++; printf("  FAIL MiSTer was not told once of the change: count %d to %d\n", count, next); }
	return bad != 0;
}
