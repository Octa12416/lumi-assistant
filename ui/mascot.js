// Mouthless Marshmallow Lumi Mascot (60 FPS Canvas, 100% eye-expressive)
export const LUMI_COLORS = {
  naranja:  { name: "🍊 Naranja Solar",  body: "#FB923C", border: "#EA580C", glow: "#FFEDD5" },
  dorado:   { name: "✨ Dorado Real",    body: "#FBBF24", border: "#D97706", glow: "#FEF3C7" },
  rosa:     { name: "🌸 Rosa Sakura",    body: "#F472B6", border: "#DB2777", glow: "#FCE7F3" },
  violeta:  { name: "🔮 Violeta Galaxia",body: "#C084FC", border: "#9333EA", glow: "#F3E8FF" },
  celeste:  { name: "💎 Celeste Neón",   body: "#38BDF8", border: "#0284C7", glow: "#E0F2FE" },
  menta:    { name: "🌿 Menta Fresca",   body: "#34D399", border: "#059669", glow: "#D1FAE5" },
};

export const LUMI_OUTFITS = [
  ["ninguno", "Clásico"],
  ["tematico", "🎉 Temático"],
  ["navidad", "🎅 Navidad"],
  ["halloween", "🎃 Halloween"],
  ["corona", "Corona"],
  ["lentes", "Lentes"],
  ["auriculares", "Auriculares"],
  ["gorro_mago", "Mago"],
  ["moño", "Moño"],
  ["astronauta", "Astronauta"],
];

export function getSeasonalOutfit(date = new Date()) {
  const m = date.getMonth() + 1; // 1..12
  const d = date.getDate();
  if (m === 12 || (m === 1 && d <= 6)) return "navidad";
  if ((m === 10 && d >= 15) || (m === 11 && d <= 2)) return "halloween";
  if (m === 2 && d >= 10 && d <= 16) return "san_valentin";
  if ((m === 9 && d >= 21) || (m === 10 && d < 15)) return "primavera";
  return "corona";
}

const STATE_PALETTES = {
  listening: { body: "#FF5722", border: "#DC2626", glow: "#FFE4D6" },
  thinking:  { body: "#F59E0B", border: "#B45309", glow: "#FEF3C7" },
  error:     { body: "#F87171", border: "#DC2626", glow: "#FEE2E2" },
};

export class LumiMascot {
  constructor(canvas, opts = {}) {
    this.canvas = canvas;
    this.ctx = canvas.getContext("2d");
    this.size = opts.size || 40;
    this.color = opts.color || "naranja";
    this.outfit = opts.outfit || "ninguno";
    this.mood = opts.mood || "idle";
    this.animated = opts.animated !== false;
    this.interactive = opts.interactive !== false;
    this.onClick = opts.onClick || null;

    this.t = Math.random() * 6;
    this.targetLevel = 0;
    this.smoothLevel = 0;
    this.typingProgress = 0.5;
    this.blinkTimer = 2.0 + Math.random() * 3.0;
    this.blinkProgress = 0;
    this.blinking = false;
    this.clickTimer = 0;
    this.clickStyle = 0;
    this.rafId = null;

    // Smoothly interpolated motion state so mood transitions never snap
    this.curBob = 0;
    this.curTilt = 0;
    this.curShiftX = 0;
    this.curSqX = 1;
    this.curSqY = 1;
    this.curLookX = 0;
    this.curLookY = 0;

    this._setupCanvas();
    if (this.interactive) {
      this.canvas.style.cursor = "pointer";
      this.canvas.addEventListener("click", (e) => {
        e.stopPropagation();
        this.reactClick();
        if (this.onClick) this.onClick();
      });
    }
    this.draw();
    if (this.animated) this.start();
  }

  _setupCanvas() {
    const dpr = window.devicePixelRatio || 1;
    this.canvas.width = Math.round(this.size * dpr);
    this.canvas.height = Math.round(this.size * dpr);
    this.canvas.style.width = `${this.size}px`;
    this.canvas.style.height = `${this.size}px`;
    this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  }

  setMood(m) { this.mood = m || "idle"; if (!this.animated) this.draw(); }
  setAppearance(color, outfit) {
    this.color = LUMI_COLORS[color] ? color : "naranja";
    this.outfit = outfit || "ninguno";
    if (!this.animated) this.draw();
  }
  setMicLevel(lvl) { this.targetLevel = Math.max(0, Math.min(1, lvl || 0)); }
  setTypingProgress(p) { this.typingProgress = Math.max(0, Math.min(1, p)); }

  reactClick() {
    this.clickTimer = 1.0;
    this.clickStyle = (this.clickStyle + 1) % 3;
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

  stop() {
    if (this.rafId) cancelAnimationFrame(this.rafId);
    this.rafId = null;
  }

  _tick() {
    this.t += 0.042;
    this.smoothLevel += (this.targetLevel - this.smoothLevel) * 0.2;
    if (this.mood !== "listening") this.targetLevel *= 0.88;
    if (this.clickTimer > 0) this.clickTimer = Math.max(0, this.clickTimer - 0.015);

    this.blinkTimer -= 0.016;
    if (this.blinkTimer <= 0 && !this.blinking) {
      this.blinking = true;
      this.blinkProgress = 0;
      this.blinkTimer = 2.8 + Math.random() * 3.0;
    }
    if (this.blinking) {
      this.blinkProgress += 0.16;
      if (this.blinkProgress >= 2.0) {
        this.blinking = false;
        this.blinkProgress = 0;
      }
    }
  }

  _roundRectPath(ctx, x, y, w, h, r) {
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
    const s = this.size;
    const scale = s / 42.0;
    const cx = s / 2.0;
    ctx.clearRect(0, 0, s, s);

    const pal = STATE_PALETTES[this.mood] || LUMI_COLORS[this.color] || LUMI_COLORS.naranja;
    let targetJump = 0, targetTilt = 0, targetShiftX = 0, targetSqX = 1, targetSqY = 1, targetBob = 0;

    if (this.clickTimer > 0) {
      const p = this.clickTimer;
      targetJump = -Math.abs(Math.sin(p * Math.PI * 1.5)) * (s * 0.11);
      targetTilt += Math.sin(p * Math.PI * 3.0) * 0.15;
      targetSqX = 1 + Math.sin(p * Math.PI * 1.5) * 0.07;
      targetSqY = 1 - Math.sin(p * Math.PI * 1.5) * 0.05;
    }

    if (this.mood === "music") {
      const g = Math.sin(this.t * 2.0);
      targetBob = -Math.abs(g) * (s * 0.065);
      targetTilt += g * 0.16;
      targetShiftX = g * (s * 0.045);
      targetSqX *= 1 + Math.abs(g) * 0.04;
      targetSqY *= 1 - Math.abs(g) * 0.03;
    } else if (this.mood === "listening") {
      targetBob = -this.smoothLevel * (s * 0.09) + Math.sin(this.t * 2.0) * 0.6 * scale;
      targetTilt += 0.14 + Math.sin(this.t * 1.3) * 0.035;
    } else if (this.mood === "typing") {
      targetBob = Math.sin(this.t * 1.1) * 0.5 * scale;
      targetTilt += 0.08;
      targetShiftX = 1.4 * scale;
    } else if (this.mood === "thinking") {
      targetBob = Math.sin(this.t * 1.0) * 0.8 * scale;
      targetTilt += -0.11 + Math.sin(this.t * 0.8) * 0.035;
    } else if (this.mood === "hover") {
      targetBob = -Math.abs(Math.sin(this.t * 1.5)) * (s * 0.05);
    } else if (this.mood === "speaking") {
      const p = Math.sin(this.t * 2.8);
      targetBob = p * 0.9 * scale;
      targetTilt += Math.sin(this.t * 1.8) * 0.065;
      targetSqY *= 1 + p * 0.03;
      targetSqX *= 1 - p * 0.025;
    } else if (this.animated) {
      targetBob = Math.sin(this.t * 0.9) * 0.8 * scale;
    }

    const k = this.animated ? 0.16 : 1.0;
    this.curBob += (targetBob + targetJump - this.curBob) * k;
    this.curTilt += (targetTilt - this.curTilt) * k;
    this.curShiftX += (targetShiftX - this.curShiftX) * k;
    this.curSqX += (targetSqX - this.curSqX) * k;
    this.curSqY += (targetSqY - this.curSqY) * k;

    const cxDraw = cx + this.curShiftX;
    const cy = s * 0.58 + this.curBob;
    const rx = s * 0.305 * this.curSqX;
    const ry = s * 0.275 * this.curSqY;
    const tilt = this.curTilt;

    // Soft warm aura
    const auraR = rx * (1.42 + (this.mood === "listening" ? this.smoothLevel * 0.32 : 0.06 * Math.sin(this.t)));
    const aura = ctx.createRadialGradient(cxDraw, cy, 0, cxDraw, cy, auraR);
    const glowHex = this.mood === "music" ? "#4ADE80" : pal.body;
    aura.addColorStop(0, glowHex + "66");
    aura.addColorStop(1, glowHex + "00");
    ctx.fillStyle = aura;
    ctx.beginPath();
    ctx.arc(cxDraw, cy, auraR, 0, Math.PI * 2);
    ctx.fill();

    // Floating mood effects
    if (this.clickTimer > 0) {
      const p = 1 - this.clickTimer;
      for (let k = 0; k < 5; k++) {
        const ang = (k * 2 * Math.PI) / 5 + p * 1.4;
        const dist = rx * (1.15 + p * 0.5);
        ctx.fillStyle = k % 2 === 0 ? "#FDE047" : pal.glow;
        ctx.globalAlpha = this.clickTimer;
        ctx.beginPath();
        ctx.arc(cxDraw + Math.cos(ang) * dist, cy + Math.sin(ang) * dist * 0.85, 2.0 * scale, 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.globalAlpha = 1;
    } else if (this.mood === "thinking") {
      [[1.05, -0.55, 1.5], [1.28, -0.95, 2.1], [1.42, -1.42, 2.7]].forEach(([dx, dy, r], i) => {
        ctx.fillStyle = "#FEF3C7";
        ctx.globalAlpha = 0.55 + 0.35 * Math.sin(this.t * 2.5 - i * 0.9);
        ctx.beginPath();
        ctx.arc(cxDraw + rx * dx, cy + ry * dy, r * scale, 0, Math.PI * 2);
        ctx.fill();
      });
      ctx.globalAlpha = 1;
    } else if (this.mood === "music" && s >= 30) {
      ctx.font = `bold ${Math.max(8, Math.round(8 * scale))}px Segoe UI Symbol, sans-serif`;
      ["♪", "♫"].forEach((sym, i) => {
        const phase = (this.t * 0.9 + i * 1.5) % 2.4;
        ctx.globalAlpha = Math.max(0, 1 - Math.abs(phase - 1.2) / 1.2);
        ctx.fillStyle = i === 0 ? "#4ADE80" : "#FDE047";
        const nx = cxDraw + rx * (i === 0 ? 0.95 : -1.25) + Math.sin(this.t * 2 + i) * 2 * scale;
        const ny = cy - ry * 0.6 - phase * 6 * scale;
        ctx.fillText(sym, nx, ny);
      });
      ctx.globalAlpha = 1;
    }

    // Marshmallow squircle body
    ctx.save();
    ctx.translate(cxDraw, cy);
    ctx.rotate(tilt);

    const grad = ctx.createRadialGradient(-rx * 0.3, -ry * 0.42, rx * 0.1, 0, 0, rx * 1.5);
    grad.addColorStop(0, pal.glow);
    grad.addColorStop(0.38, pal.body);
    grad.addColorStop(1, pal.border);

    this._roundRectPath(ctx, -rx, -ry, rx * 2, ry * 2, Math.min(rx, ry) * 0.68);
    ctx.fillStyle = grad;
    ctx.fill();
    ctx.lineWidth = Math.max(1.2, 1.4 * scale);
    ctx.strokeStyle = pal.border;
    ctx.stroke();

    // Specular marshmallow highlight
    ctx.fillStyle = "rgba(255,255,255,0.45)";
    ctx.beginPath();
    ctx.ellipse(-rx * 0.35, -ry * 0.52, rx * 0.28, ry * 0.13, -0.3, 0, Math.PI * 2);
    ctx.fill();

    // Cheek blush
    ctx.fillStyle = "rgba(255,110,140,0.28)";
    ctx.beginPath();
    ctx.ellipse(-rx * 0.58, ry * 0.18, rx * 0.19, ry * 0.12, 0, 0, Math.PI * 2);
    ctx.ellipse(rx * 0.58, ry * 0.18, rx * 0.19, ry * 0.12, 0, 0, Math.PI * 2);
    ctx.fill();

    // Expressive eyes (mouthless!)
    this._drawEyes(ctx, rx, ry, scale);

    // Vector outfit
    this._drawOutfit(ctx, rx, ry, scale);

    ctx.restore();
  }

  _drawEyes(ctx, rx, ry, scale) {
    const eyeSep = rx * 0.40;
    const eyeY = -ry * 0.04;
    const eyeW = rx * 0.22;
    let eyeH = ry * 0.33;

    let targetLookX = 0, targetLookY = 0;
    if (this.mood === "typing") {
      targetLookX = (this.typingProgress - 0.5) * rx * 0.22;
      targetLookY = ry * 0.14;
    } else if (this.mood === "thinking") {
      targetLookX = Math.sin(this.t * 0.9) * rx * 0.16;
      targetLookY = -ry * 0.15;
    } else if (this.mood === "listening") {
      eyeH *= 1.15 + this.smoothLevel * 0.18;
    }
    const lk = this.animated ? 0.18 : 1.0;
    this.curLookX += (targetLookX - this.curLookX) * lk;
    this.curLookY += (targetLookY - this.curLookY) * lk;
    const lookX = this.curLookX;
    const lookY = this.curLookY;

    const blinkFactor = this.blinking ? 1 - Math.abs(1 - this.blinkProgress) : 0;

    [-1, 1].forEach((side) => {
      const ex = side * eyeSep + lookX;
      const ey = eyeY + lookY;

      // Happy curved arcs on hover / music / click wink
      if (this.mood === "hover" || this.mood === "music" || (this.clickTimer > 0 && this.clickStyle === 0 && side === 1)) {
        ctx.strokeStyle = "#18100C";
        ctx.lineWidth = Math.max(1.8, 2.2 * scale);
        ctx.lineCap = "round";
        ctx.beginPath();
        ctx.arc(ex, ey + eyeH * 0.15, eyeW * 0.95, Math.PI * 1.12, Math.PI * 1.88);
        ctx.stroke();
        return;
      }

      if (this.mood === "error") {
        ctx.strokeStyle = "#18100C";
        ctx.lineWidth = Math.max(1.6, 2.0 * scale);
        ctx.lineCap = "round";
        const r = eyeW * 0.72;
        ctx.beginPath();
        ctx.moveTo(ex - r, ey - r); ctx.lineTo(ex + r, ey + r);
        ctx.moveTo(ex + r, ey - r); ctx.lineTo(ex - r, ey + r);
        ctx.stroke();
        return;
      }

      const curH = Math.max(1.2, eyeH * (1 - blinkFactor * 0.92));
      ctx.fillStyle = "#18100C";
      ctx.beginPath();
      ctx.ellipse(ex, ey, eyeW, curH, 0, 0, Math.PI * 2);
      ctx.fill();

      if (curH > eyeH * 0.45) {
        // Big glossy sparkle + tiny secondary sparkle
        ctx.fillStyle = this.clickTimer > 0 && this.clickStyle === 1 ? "#FDE047" : "#FFFFFF";
        ctx.beginPath();
        ctx.arc(ex - eyeW * 0.28, ey - curH * 0.28, Math.max(1.0, eyeW * 0.36), 0, Math.PI * 2);
        ctx.fill();
        ctx.fillStyle = "rgba(255,255,255,0.75)";
        ctx.beginPath();
        ctx.arc(ex + eyeW * 0.25, ey + curH * 0.28, Math.max(0.6, eyeW * 0.18), 0, Math.PI * 2);
        ctx.fill();
      }
    });
  }

  _drawOutfit(ctx, rx, ry, scale) {
    const activeOutfit = this.outfit === "tematico" ? getSeasonalOutfit() : this.outfit;
    if (activeOutfit === "navidad") {
      // Gorro navideño rojo con borde blanco mullido y pompón
      ctx.fillStyle = "#DC2626";
      ctx.strokeStyle = "#991B1B";
      ctx.lineWidth = Math.max(1, 1.1 * scale);
      ctx.beginPath();
      ctx.moveTo(-rx * 0.72, -ry * 0.80);
      ctx.quadraticCurveTo(-rx * 0.15, -ry * 1.95, rx * 0.68, -ry * 1.32);
      ctx.quadraticCurveTo(rx * 0.42, -ry * 1.18, rx * 0.62, -ry * 0.80);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
      // Borde blanco mullido
      ctx.fillStyle = "#FFFFFF";
      this._roundRectPath(ctx, -rx * 0.80, -ry * 0.96, rx * 1.56, ry * 0.30, 5 * scale);
      ctx.fill();
      // Pompón blanco en la punta
      ctx.beginPath();
      ctx.arc(rx * 0.72, -ry * 1.24, 3.0 * scale, 0, Math.PI * 2);
      ctx.fill();
    } else if (activeOutfit === "halloween") {
      // Sombrero de bruja violeta oscuro con cinta naranja y hebilla dorada
      ctx.fillStyle = "#2E1065";
      ctx.strokeStyle = "#A855F7";
      ctx.lineWidth = Math.max(1, 1.1 * scale);
      ctx.beginPath();
      ctx.ellipse(0, -ry * 0.86, rx * 1.05, ry * 0.24, 0, 0, Math.PI * 2);
      ctx.fill(); ctx.stroke();
      ctx.beginPath();
      ctx.moveTo(-rx * 0.56, -ry * 0.88);
      ctx.quadraticCurveTo(-rx * 0.1, -ry * 1.95, rx * 0.36, -ry * 1.85);
      ctx.lineTo(rx * 0.56, -ry * 0.88);
      ctx.closePath();
      ctx.fill(); ctx.stroke();
      // Cinta naranja + hebilla dorada
      ctx.fillStyle = "#F97316";
      this._roundRectPath(ctx, -rx * 0.52, -ry * 1.04, rx * 1.04, ry * 0.20, 2 * scale);
      ctx.fill();
      ctx.strokeStyle = "#FACC15";
      ctx.lineWidth = Math.max(1.1, 1.2 * scale);
      ctx.strokeRect(-rx * 0.13, -ry * 1.05, rx * 0.26, ry * 0.22);
    } else if (activeOutfit === "san_valentin") {
      // Corazoncito flotante brillante arriba de la cabeza
      ctx.fillStyle = "#FB7185";
      ctx.strokeStyle = "#BE123C";
      ctx.lineWidth = Math.max(0.9, 1.0 * scale);
      const hx = 0, hy = -ry * 1.28, hs = 4.2 * scale;
      ctx.beginPath();
      ctx.moveTo(hx, hy + hs * 0.7);
      ctx.bezierCurveTo(hx - hs, hy, hx - hs, hy - hs * 0.9, hx, hy - hs * 0.3);
      ctx.bezierCurveTo(hx + hs, hy - hs * 0.9, hx + hs, hy, hx, hy + hs * 0.7);
      ctx.fill(); ctx.stroke();
    } else if (activeOutfit === "primavera") {
      // Florcita pastel arriba de Lumi
      const fx = rx * 0.38, fy = -ry * 0.95, fr = 2.6 * scale;
      ctx.fillStyle = "#F9A8D4";
      for (let i = 0; i < 5; i++) {
        const a = (i * 2 * Math.PI) / 5;
        ctx.beginPath();
        ctx.arc(fx + Math.cos(a) * fr * 0.95, fy + Math.sin(a) * fr * 0.95, fr * 0.68, 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.fillStyle = "#FDE047";
      ctx.beginPath();
      ctx.arc(fx, fy, fr * 0.55, 0, Math.PI * 2);
      ctx.fill();
    } else if (activeOutfit === "corona") {
      ctx.fillStyle = "#FACC15";
      ctx.strokeStyle = "#B45309";
      ctx.lineWidth = Math.max(1, 1.1 * scale);
      ctx.beginPath();
      ctx.moveTo(-rx * 0.48, -ry * 0.85);
      ctx.lineTo(-rx * 0.56, -ry * 1.42);
      ctx.lineTo(-rx * 0.20, -ry * 1.10);
      ctx.lineTo(0, -ry * 1.54);
      ctx.lineTo(rx * 0.20, -ry * 1.10);
      ctx.lineTo(rx * 0.56, -ry * 1.42);
      ctx.lineTo(rx * 0.48, -ry * 0.85);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
      ctx.fillStyle = "#EF4444";
      ctx.beginPath();
      ctx.arc(0, -ry * 1.02, 1.6 * scale, 0, Math.PI * 2);
      ctx.fill();
    } else if (activeOutfit === "lentes") {
      ctx.fillStyle = "#0F172A";
      ctx.strokeStyle = "#F97316";
      ctx.lineWidth = Math.max(1.1, 1.2 * scale);
      const gw = rx * 0.68, gh = ry * 0.46;
      this._roundRectPath(ctx, -rx * 0.78, -ry * 0.28, gw, gh, 3 * scale);
      ctx.fill(); ctx.stroke();
      this._roundRectPath(ctx, rx * 0.10, -ry * 0.28, gw, gh, 3 * scale);
      ctx.fill(); ctx.stroke();
      ctx.beginPath();
      ctx.moveTo(-rx * 0.10, -ry * 0.10);
      ctx.lineTo(rx * 0.10, -ry * 0.10);
      ctx.stroke();
    } else if (activeOutfit === "auriculares") {
      ctx.strokeStyle = "#1E293B";
      ctx.lineWidth = Math.max(2, 2.6 * scale);
      ctx.beginPath();
      ctx.arc(0, -ry * 0.05, rx * 1.08, Math.PI * 1.05, Math.PI * 1.95);
      ctx.stroke();
      ctx.fillStyle = "#F97316";
      this._roundRectPath(ctx, -rx * 1.24, -ry * 0.32, rx * 0.26, ry * 0.68, 3 * scale);
      ctx.fill();
      this._roundRectPath(ctx, rx * 0.98, -ry * 0.32, rx * 0.26, ry * 0.68, 3 * scale);
      ctx.fill();
    } else if (activeOutfit === "gorro_mago") {
      ctx.fillStyle = "#4C1D95";
      ctx.strokeStyle = "#C084FC";
      ctx.lineWidth = Math.max(1, 1.1 * scale);
      ctx.beginPath();
      ctx.ellipse(0, -ry * 0.88, rx * 0.92, ry * 0.22, 0, 0, Math.PI * 2);
      ctx.fill(); ctx.stroke();
      ctx.beginPath();
      ctx.moveTo(-rx * 0.54, -ry * 0.90);
      ctx.lineTo(rx * 0.12, -ry * 1.95);
      ctx.lineTo(rx * 0.54, -ry * 0.90);
      ctx.closePath();
      ctx.fill(); ctx.stroke();
      ctx.fillStyle = "#FDE047";
      ctx.beginPath();
      ctx.arc(0, -ry * 1.32, 1.8 * scale, 0, Math.PI * 2);
      ctx.fill();
    } else if (activeOutfit === "moño") {
      ctx.fillStyle = "#EC4899";
      ctx.strokeStyle = "#9D174D";
      ctx.lineWidth = Math.max(0.9, 1.0 * scale);
      ctx.beginPath();
      ctx.ellipse(-rx * 0.32, -ry * 0.95, rx * 0.28, ry * 0.20, -0.25, 0, Math.PI * 2);
      ctx.ellipse(rx * 0.32, -ry * 0.95, rx * 0.28, ry * 0.20, 0.25, 0, Math.PI * 2);
      ctx.fill(); ctx.stroke();
      ctx.fillStyle = "#FBCFE8";
      ctx.beginPath();
      ctx.arc(0, -ry * 0.95, rx * 0.14, 0, Math.PI * 2);
      ctx.fill();
    } else if (activeOutfit === "astronauta") {
      ctx.strokeStyle = "rgba(224,242,254,0.85)";
      ctx.lineWidth = Math.max(1.5, 1.8 * scale);
      ctx.fillStyle = "rgba(186,230,253,0.14)";
      ctx.beginPath();
      ctx.arc(0, -ry * 0.02, rx * 1.22, 0, Math.PI * 2);
      ctx.fill(); ctx.stroke();
    }
  }
}
