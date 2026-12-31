// Cozy 60 FPS animated room for Lumi in the Settings Hub:
// Rests on a warm bed when idle, smoothly hops to her glowing desk when working!
import { LUMI_COLORS, getSeasonalOutfit } from "./mascot.js";

export class LumiRoom {
  constructor(canvas, opts = {}) {
    this.canvas = canvas;
    this.ctx = canvas.getContext("2d");
    this.w = opts.width || 520;
    this.h = opts.height || 235;
    this.color = opts.color || "naranja";
    this.outfit = opts.outfit || "ninguno";
    this.mood = opts.mood || "idle";
    this.previewWorking = false;

    this.t = 0;
    // 0 = cozy bed (left), 1 = desk chair (right)
    this.deskProgress = 0;
    this.blinkTimer = 2.4;
    this.blinkProg = 0;
    this.blinking = false;
    this.rafId = null;

    this._setup();
    this.canvas.style.cursor = "pointer";
    this.canvas.addEventListener("click", (e) => {
      const rect = this.canvas.getBoundingClientRect();
      const x = ((e.clientX - rect.left) / rect.width) * this.w;
      this.previewWorking = x > this.w * 0.5;
    });
    this.start();
  }

  _setup() {
    const dpr = window.devicePixelRatio || 1;
    this.canvas.width = Math.round(this.w * dpr);
    this.canvas.height = Math.round(this.h * dpr);
    this.canvas.style.width = "100%";
    this.canvas.style.maxWidth = `${this.w}px`;
    this.canvas.style.height = "auto";
    this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  }

  setAppearance(color, outfit) {
    this.color = LUMI_COLORS[color] ? color : "naranja";
    this.outfit = outfit || "ninguno";
  }

  setMood(mood) {
    this.mood = mood || "idle";
    if (this.mood !== "idle") this.previewWorking = false;
  }

  isWorking() {
    return (
      this.previewWorking ||
      this.mood === "thinking" ||
      this.mood === "listening" ||
      this.mood === "speaking" ||
      this.mood === "typing"
    );
  }

  start() {
    if (this.rafId) return;
    const loop = () => {
      this._tick();
      this.draw();
      this.rafId = requestAnimationFrame(loop);
    };
    this.rafId = requestAnimationFrame(loop);
  }

  _tick() {
    this.t += 0.036;
    const target = this.isWorking() ? 1.0 : 0.0;
    this.deskProgress += (target - this.deskProgress) * 0.085;
    if (Math.abs(target - this.deskProgress) < 0.002) this.deskProgress = target;

    this.blinkTimer -= 0.016;
    if (this.blinkTimer <= 0 && !this.blinking) {
      this.blinking = true;
      this.blinkProg = 0;
      this.blinkTimer = 2.6 + Math.random() * 3.0;
    }
    if (this.blinking) {
      this.blinkProg += 0.16;
      if (this.blinkProg >= 2.0) {
        this.blinking = false;
        this.blinkProg = 0;
      }
    }
  }

  _rr(ctx, x, y, w, h, r) {
    const rr = Math.min(r, w / 2, h / 2);
    ctx.beginPath();
    ctx.moveTo(x + rr, y);
    ctx.lineTo(x + w - rr, y);
    ctx.quadraticCurveTo(x + w, y, x + w, y + rr);
    ctx.lineTo(x + w, y + h - rr);
    ctx.quadraticCurveTo(x + w, y + h, x + w - rr, y + h);
    ctx.lineTo(x + rr, y + h);
    ctx.quadraticCurveTo(x, y + h, x, y + h - rr);
    ctx.lineTo(x, y + rr);
    ctx.quadraticCurveTo(x, y, x + rr, y);
    ctx.closePath();
  }

  draw() {
    const ctx = this.ctx;
    const w = this.w, h = this.h;
    const working = this.isWorking();
    const hour = new Date().getHours();
    const isNight = hour < 6 || hour >= 20;

    // 1. Cozy room wall + floor
    const wallGrad = ctx.createLinearGradient(0, 0, 0, h * 0.76);
    wallGrad.addColorStop(0, "#1B1513");
    wallGrad.addColorStop(1, "#261D19");
    ctx.fillStyle = wallGrad;
    ctx.fillRect(0, 0, w, h);

    // Wooden floor
    const floorGrad = ctx.createLinearGradient(0, h * 0.76, 0, h);
    floorGrad.addColorStop(0, "#33231B");
    floorGrad.addColorStop(1, "#211611");
    ctx.fillStyle = floorGrad;
    ctx.fillRect(0, h * 0.76, w, h * 0.24);
    ctx.strokeStyle = "rgba(251, 146, 60, 0.14)";
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(0, h * 0.76);
    ctx.lineTo(w, h * 0.76);
    ctx.stroke();

    // 2. Window (real day/night sky)
    const winX = w * 0.38, winY = 22, winW = 122, winH = 74;
    const skyGrad = ctx.createLinearGradient(winX, winY, winX, winY + winH);
    if (isNight) {
      skyGrad.addColorStop(0, "#0F172A");
      skyGrad.addColorStop(1, "#1E1B4B");
    } else {
      skyGrad.addColorStop(0, "#38BDF8");
      skyGrad.addColorStop(1, "#FDBA74");
    }
    this._rr(ctx, winX, winY, winW, winH, 10);
    ctx.fillStyle = skyGrad;
    ctx.fill();
    ctx.strokeStyle = "#4A352A";
    ctx.lineWidth = 4;
    ctx.stroke();
    // Stars or sun
    if (isNight) {
      ctx.fillStyle = "#FEF08A";
      ctx.beginPath(); ctx.arc(winX + 94, winY + 22, 8, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = "#1E1B4B";
      ctx.beginPath(); ctx.arc(winX + 98, winY + 19, 7, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = "rgba(255,255,255,0.8)";
      [[24, 20], [50, 14], [38, 38], [72, 30]].forEach(([sx, sy], i) => {
        ctx.globalAlpha = 0.5 + 0.5 * Math.sin(this.t * 1.4 + i);
        ctx.beginPath(); ctx.arc(winX + sx, winY + sy, 1.4, 0, Math.PI * 2); ctx.fill();
      });
      ctx.globalAlpha = 1;
    } else {
      ctx.fillStyle = "#FDE047";
      ctx.beginPath(); ctx.arc(winX + 92, winY + 24, 10, 0, Math.PI * 2); ctx.fill();
    }
    // Window crossbars
    ctx.strokeStyle = "#4A352A";
    ctx.lineWidth = 2.5;
    ctx.beginPath();
    ctx.moveTo(winX + winW / 2, winY); ctx.lineTo(winX + winW / 2, winY + winH);
    ctx.moveTo(winX, winY + winH / 2); ctx.lineTo(winX + winW, winY + winH / 2);
    ctx.stroke();

    // 3. LEFT SIDE: Cozy Bed + warm lamp
    const bedX = 34, bedY = 148, bedW = 148, bedH = 44;
    // Soft bedside lamp glow
    const lampGlow = ctx.createRadialGradient(bedX + 12, bedY - 26, 2, bedX + 12, bedY - 26, 56);
    lampGlow.addColorStop(0, "rgba(251, 146, 60, 0.28)");
    lampGlow.addColorStop(1, "rgba(251, 146, 60, 0)");
    ctx.fillStyle = lampGlow;
    ctx.beginPath(); ctx.arc(bedX + 12, bedY - 26, 56, 0, Math.PI * 2); ctx.fill();

    // Headboard
    this._rr(ctx, bedX - 4, bedY - 24, 16, 68, 6);
    ctx.fillStyle = "#5C3D2E";
    ctx.fill();
    // Mattress & pillow
    this._rr(ctx, bedX + 8, bedY + 2, bedW - 8, 26, 8);
    ctx.fillStyle = "#FFF7ED";
    ctx.fill();
    this._rr(ctx, bedX + 14, bedY - 8, 36, 16, 7);
    ctx.fillStyle = "#FFEDD5";
    ctx.fill();
    // Cozy orange-amber blanket
    this._rr(ctx, bedX + 52, bedY + 1, bedW - 50, 29, 9);
    const blkGrad = ctx.createLinearGradient(bedX + 52, bedY, bedX + bedW, bedY + 30);
    blkGrad.addColorStop(0, "#EA580C");
    blkGrad.addColorStop(1, "#9A3412");
    ctx.fillStyle = blkGrad;
    ctx.fill();
    // Wooden frame & legs
    this._rr(ctx, bedX, bedY + 26, bedW + 4, 14, 5);
    ctx.fillStyle = "#5C3D2E";
    ctx.fill();
    ctx.fillRect(bedX + 6, bedY + 38, 8, 12);
    ctx.fillRect(bedX + bedW - 10, bedY + 38, 8, 12);

    // 4. RIGHT SIDE: Virtual Desk + Monitor + Chair
    const deskX = 328, deskY = 142, deskW = 156;
    // Chair behind Lumi (slightly left of desk center)
    const chX = 354, chY = 144;
    this._rr(ctx, chX - 18, chY - 12, 12, 34, 6);
    ctx.fillStyle = "#2E2420";
    ctx.fill();
    this._rr(ctx, chX - 16, chY + 18, 36, 9, 4);
    ctx.fillStyle = "#3A2D27";
    ctx.fill();
    ctx.fillStyle = "#52423A";
    ctx.fillRect(chX, chY + 27, 4, 20);
    ctx.fillRect(chX - 12, chY + 46, 28, 4);

    // Monitor on desk
    const monX = deskX + 74, monY = deskY - 46, monW = 68, monH = 42;
    if (working || this.deskProgress > 0.5) {
      const scrGlow = ctx.createRadialGradient(monX + monW / 2, monY + monH / 2, 4, monX + monW / 2, monY + monH / 2, 72);
      scrGlow.addColorStop(0, "rgba(251, 146, 60, 0.34)");
      scrGlow.addColorStop(1, "rgba(251, 146, 60, 0)");
      ctx.fillStyle = scrGlow;
      ctx.beginPath(); ctx.arc(monX + monW / 2, monY + monH / 2, 72, 0, Math.PI * 2); ctx.fill();
    }
    this._rr(ctx, monX, monY, monW, monH, 7);
    ctx.fillStyle = "#110E0D";
    ctx.fill();
    ctx.strokeStyle = working ? "#FB923C" : "#443731";
    ctx.lineWidth = 2;
    ctx.stroke();

    // Animated code / data lines on screen when working
    if (working || this.deskProgress > 0.5) {
      const lines = [0.65, 0.45, 0.8, 0.52];
      lines.forEach((frac, i) => {
        const pulse = 0.6 + 0.4 * Math.sin(this.t * 3.2 - i * 0.9);
        ctx.fillStyle = i % 2 === 0 ? `rgba(251,146,60,${pulse})` : `rgba(253,224,71,${pulse * 0.8})`;
        this._rr(ctx, monX + 8, monY + 8 + i * 7, (monW - 16) * frac, 3.5, 2);
        ctx.fill();
      });
    } else {
      ctx.fillStyle = "rgba(255,255,255,0.12)";
      ctx.beginPath(); ctx.arc(monX + monW / 2, monY + monH / 2, 4, 0, Math.PI * 2); ctx.fill();
    }
    // Monitor stand
    ctx.fillStyle = "#443731";
    ctx.fillRect(monX + monW / 2 - 4, monY + monH, 8, 8);
    ctx.fillRect(monX + monW / 2 - 14, deskY - 2, 28, 3);

    // Desk top & legs
    this._rr(ctx, deskX, deskY, deskW, 11, 5);
    ctx.fillStyle = "#6B4634";
    ctx.fill();
    ctx.fillStyle = "#4B3023";
    ctx.fillRect(deskX + 10, deskY + 11, 9, 44);
    ctx.fillRect(deskX + deskW - 19, deskY + 11, 9, 44);

    // Tiny keyboard on desk
    this._rr(ctx, deskX + 42, deskY - 4, 28, 4, 2);
    ctx.fillStyle = working ? "#FB923C" : "#574840";
    ctx.fill();

    // 5. LUMI MASCOT — smoothly hops between Bed (x=108, y=132) and Desk Chair (x=366, y=138)
    const p = this.deskProgress;
    const ease = p * p * (3 - 2 * p);
    const hopArc = -Math.sin(p * Math.PI) * 38;
    const lx = 108 + (366 - 108) * ease;
    const ly = 132 + (136 - 132) * ease + hopArc + Math.sin(this.t * (working ? 2.4 : 1.1)) * (working ? 2.2 : 1.6);

    this._drawLumiInRoom(ctx, lx, ly, working);

    // 6. Floating cozy zZz on bed OR working sparkles at desk
    if (!working && this.deskProgress < 0.15 && this.mood !== "music") {
      ctx.font = "bold 12px Segoe UI, sans-serif";
      ["z", "Z"].forEach((ch, i) => {
        const ph = (this.t * 0.45 + i * 0.9) % 1.8;
        ctx.globalAlpha = Math.max(0, 1 - Math.abs(ph - 0.9) / 0.9) * 0.75;
        ctx.fillStyle = "#FDBA74";
        ctx.fillText(ch, lx + 18 + i * 9 + Math.sin(this.t + i) * 3, ly - 20 - ph * 14);
      });
      ctx.globalAlpha = 1;
    } else if (this.mood === "music") {
      ctx.font = "bold 14px Segoe UI Symbol, sans-serif";
      ["♪", "♫"].forEach((sym, i) => {
        const ph = (this.t * 0.8 + i * 1.1) % 2.0;
        ctx.globalAlpha = Math.max(0, 1 - Math.abs(ph - 1.0));
        ctx.fillStyle = i === 0 ? "#4ADE80" : "#FDE047";
        ctx.fillText(sym, lx + (i === 0 ? 22 : -28), ly - 16 - ph * 12);
      });
      ctx.globalAlpha = 1;
    } else if (working && this.deskProgress > 0.8) {
      for (let i = 0; i < 3; i++) {
        const ph = (this.t * 2.2 + i * 1.1) % 1.8;
        ctx.globalAlpha = Math.max(0, 1 - ph / 1.8);
        ctx.fillStyle = i % 2 === 0 ? "#FDE047" : "#FB923C";
        ctx.beginPath();
        ctx.arc(deskX + 48 + i * 8, deskY - 8 - ph * 12, 2.2, 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.globalAlpha = 1;
    }

    // Subtle labels on floor
    ctx.font = "600 10.5px Segoe UI, sans-serif";
    ctx.fillStyle = "rgba(255, 247, 237, 0.45)";
    ctx.fillText("🛏️ Camita (descanso)", 52, h - 10);
    ctx.fillText("💻 Escritorio (trabajando)", 344, h - 10);
  }

  _drawLumiInRoom(ctx, cx, cy, working) {
    const pal = LUMI_COLORS[this.color] || LUMI_COLORS.naranja;
    const rx = 20, ry = 18;
    const scale = 1.45;

    ctx.save();
    ctx.translate(cx, cy);
    if (working) ctx.rotate(0.06);

    // Warm aura
    const aura = ctx.createRadialGradient(0, 0, 2, 0, 0, rx * 1.6);
    aura.addColorStop(0, pal.body + "55");
    aura.addColorStop(1, pal.body + "00");
    ctx.fillStyle = aura;
    ctx.beginPath(); ctx.arc(0, 0, rx * 1.6, 0, Math.PI * 2); ctx.fill();

    // Marshmallow body
    const grad = ctx.createRadialGradient(-rx * 0.3, -ry * 0.4, 2, 0, 0, rx * 1.45);
    grad.addColorStop(0, pal.glow);
    grad.addColorStop(0.4, pal.body);
    grad.addColorStop(1, pal.border);
    this._rr(ctx, -rx, -ry, rx * 2, ry * 2, 12);
    ctx.fillStyle = grad;
    ctx.fill();
    ctx.strokeStyle = pal.border;
    ctx.lineWidth = 1.6;
    ctx.stroke();

    // Blush
    ctx.fillStyle = "rgba(255,110,140,0.3)";
    ctx.beginPath();
    ctx.ellipse(-rx * 0.56, ry * 0.2, 3.8, 2.2, 0, 0, Math.PI * 2);
    ctx.ellipse(rx * 0.56, ry * 0.2, 3.8, 2.2, 0, 0, Math.PI * 2);
    ctx.fill();

    // Eyes (looking right toward monitor when working!)
    const lookX = working ? 3.5 : 0;
    const lookY = working ? -1.0 : 0;
    const blink = this.blinking ? 1 - Math.abs(1 - this.blinkProg) : 0;
    [-1, 1].forEach((side) => {
      const ex = side * 7.5 + lookX;
      const ey = -1 + lookY;
      const eh = Math.max(1.2, 5.8 * (1 - blink * 0.9));
      ctx.fillStyle = "#18100C";
      ctx.beginPath(); ctx.ellipse(ex, ey, 4.0, eh, 0, 0, Math.PI * 2); ctx.fill();
      if (eh > 2.8) {
        ctx.fillStyle = "#FFFFFF";
        ctx.beginPath(); ctx.arc(ex - 1.2, ey - 1.5, 1.4, 0, Math.PI * 2); ctx.fill();
      }
    });

    // Outfit (matches Lumi's active outfit including seasonal!)
    const active = this.outfit === "tematico" ? getSeasonalOutfit() : this.outfit;
    if (active === "corona") {
      ctx.fillStyle = "#FACC15"; ctx.strokeStyle = "#B45309"; ctx.lineWidth = 1.1;
      ctx.beginPath();
      ctx.moveTo(-9, -ry * 0.85); ctx.lineTo(-11, -ry * 1.42); ctx.lineTo(-4, -ry * 1.1);
      ctx.lineTo(0, -ry * 1.54); ctx.lineTo(4, -ry * 1.1); ctx.lineTo(11, -ry * 1.42);
      ctx.lineTo(9, -ry * 0.85); ctx.closePath(); ctx.fill(); ctx.stroke();
    } else if (active === "navidad") {
      ctx.fillStyle = "#DC2626";
      ctx.beginPath();
      ctx.moveTo(-14, -ry * 0.8); ctx.quadraticCurveTo(-2, -ry * 1.9, 13, -ry * 1.3);
      ctx.lineTo(12, -ry * 0.8); ctx.closePath(); ctx.fill();
      ctx.fillStyle = "#FFFFFF";
      this._rr(ctx, -15, -ry * 0.95, 30, 5.5, 3); ctx.fill();
      ctx.beginPath(); ctx.arc(14, -ry * 1.25, 3.8, 0, Math.PI * 2); ctx.fill();
    } else if (active === "halloween") {
      ctx.fillStyle = "#2E1065"; ctx.strokeStyle = "#A855F7"; ctx.lineWidth = 1.1;
      ctx.beginPath(); ctx.ellipse(0, -ry * 0.86, 20, 4.5, 0, 0, Math.PI * 2); ctx.fill(); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(-10, -ry * 0.88); ctx.lineTo(4, -ry * 1.9); ctx.lineTo(10, -ry * 0.88); ctx.closePath(); ctx.fill(); ctx.stroke();
    } else if (active === "lentes") {
      ctx.fillStyle = "#0F172A"; ctx.strokeStyle = "#F97316"; ctx.lineWidth = 1.2;
      this._rr(ctx, -14 + lookX, -5, 11, 7, 2.5); ctx.fill(); ctx.stroke();
      this._rr(ctx, 3 + lookX, -5, 11, 7, 2.5); ctx.fill(); ctx.stroke();
    } else if (active === "auriculares") {
      ctx.strokeStyle = "#1E293B"; ctx.lineWidth = 2.6;
      ctx.beginPath(); ctx.arc(0, -1, rx * 1.08, Math.PI * 1.05, Math.PI * 1.95); ctx.stroke();
      ctx.fillStyle = "#F97316";
      this._rr(ctx, -rx * 1.22, -5, 5, 11, 2); ctx.fill();
      this._rr(ctx, rx * 0.98, -5, 5, 11, 2); ctx.fill();
    } else if (active === "moño") {
      ctx.fillStyle = "#EC4899";
      ctx.beginPath(); ctx.ellipse(-6, -ry * 0.95, 5, 3.5, -0.25, 0, Math.PI * 2);
      ctx.ellipse(6, -ry * 0.95, 5, 3.5, 0.25, 0, Math.PI * 2); ctx.fill();
    } else if (active === "astronauta") {
      ctx.strokeStyle = "rgba(224,242,254,0.85)"; ctx.lineWidth = 1.6;
      ctx.beginPath(); ctx.arc(0, 0, rx * 1.22, 0, Math.PI * 2); ctx.stroke();
    } else if (active === "gorro_mago") {
      ctx.fillStyle = "#4C1D95"; ctx.strokeStyle = "#C084FC"; ctx.lineWidth = 1.1;
      ctx.beginPath(); ctx.ellipse(0, -ry * 0.88, 18, 4, 0, 0, Math.PI * 2); ctx.fill(); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(-10, -ry * 0.9); ctx.lineTo(2, -ry * 1.9); ctx.lineTo(10, -ry * 0.9); ctx.closePath(); ctx.fill(); ctx.stroke();
    }
    void scale;
    ctx.restore();
  }
}
