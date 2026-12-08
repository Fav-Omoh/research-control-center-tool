// Draws the app icon: the lab building as a low-poly isometric model (lobby, Expanse, Bouchet
// and HQ floors, glass elevator), on the office's sky gradient.
// Usage: icon <out.iconset>   writes every size iconutil needs, each drawn at its own resolution.

import CoreGraphics
import Foundation
import ImageIO

struct Color {
    var r, g, b, a: CGFloat
    init(_ hex: UInt32, _ a: CGFloat = 1) {
        r = CGFloat((hex >> 16) & 0xff) / 255; g = CGFloat((hex >> 8) & 0xff) / 255
        b = CGFloat(hex & 0xff) / 255; self.a = a
    }
    init(r: CGFloat, g: CGFloat, b: CGFloat, a: CGFloat) { self.r = r; self.g = g; self.b = b; self.a = a }
    func shade(_ k: CGFloat) -> Color { Color(r: min(1, r * k), g: min(1, g * k), b: min(1, b * k), a: a) }
    func alpha(_ v: CGFloat) -> Color { Color(r: r, g: g, b: b, a: v) }
    var cg: CGColor { CGColor(srgbRed: r, green: g, blue: b, alpha: a) }
}

// Isometric projection, in 1024-point icon space (CoreGraphics: y up).
let unit: CGFloat = 100
let cx: CGFloat = 512, cy: CGFloat = 400
func P(_ x: CGFloat, _ y: CGFloat, _ z: CGFloat) -> CGPoint {
    CGPoint(x: cx + (x - z) * unit * 0.866, y: cy + y * unit - (x + z) * unit * 0.5)
}

var ctx: CGContext!

func poly(_ pts: [CGPoint], _ c: Color) {
    ctx.beginPath(); ctx.addLines(between: pts); ctx.closePath()
    ctx.setFillColor(c.cg); ctx.fillPath()
}

/// Box spanning x0...x1, y0...y1, z0...z1. Visible faces: left (z = z1), right (x = x1), top.
func box(_ x0: CGFloat, _ x1: CGFloat, _ y0: CGFloat, _ y1: CGFloat, _ z0: CGFloat, _ z1: CGFloat,
         _ c: Color, top: Color? = nil) {
    poly([P(x0, y0, z1), P(x1, y0, z1), P(x1, y1, z1), P(x0, y1, z1)], c.shade(0.93))
    poly([P(x1, y0, z1), P(x1, y0, z0), P(x1, y1, z0), P(x1, y1, z1)], c.shade(0.72))
    poly([P(x0, y1, z0), P(x1, y1, z0), P(x1, y1, z1), P(x0, y1, z1)], top ?? c.shade(1.12))
}

/// Pane on the left face (plane z) from u0...u1 along x, v0...v1 up.
func paneLeft(_ z: CGFloat, _ u0: CGFloat, _ u1: CGFloat, _ v0: CGFloat, _ v1: CGFloat, _ c: Color, shine: Bool = true) {
    poly([P(u0, v0, z), P(u1, v0, z), P(u1, v1, z), P(u0, v1, z)], c)
    if shine {   // a diagonal glint across the glass
        let du = (u1 - u0), dv = (v1 - v0)
        poly([P(u0, v1 - dv * 0.05, z), P(u0 + du * 0.45, v1 - dv * 0.05, z), P(u0, v0 + dv * 0.3, z)],
             Color(0xffffff, 0.35))
    }
}

/// Pane on the right face (plane x) from w0...w1 along z.
func paneRight(_ x: CGFloat, _ w0: CGFloat, _ w1: CGFloat, _ v0: CGFloat, _ v1: CGFloat, _ c: Color) {
    poly([P(x, v0, w1), P(x, v0, w0), P(x, v1, w0), P(x, v1, w1)], c)
}

func pine(_ x: CGFloat, _ z: CGFloat, _ h: CGFloat) {
    box(x - 0.06, x + 0.06, 0, 0.25, z - 0.06, z + 0.06, Color(0x8a5a3b))
    let green = Color(0x3f8f55)
    for (i, r) in [CGFloat(0.42), 0.34, 0.25].enumerated() {
        let y0 = 0.2 + CGFloat(i) * h * 0.24, apex = P(x, y0 + h * 0.42, z)
        poly([P(x - r, y0, z + r), P(x + r, y0, z + r), apex], green.shade(1.0))
        poly([P(x + r, y0, z + r), P(x + r, y0, z - r), apex], green.shade(0.74))
    }
}

func palm(_ x: CGFloat, _ z: CGFloat, _ h: CGFloat) {
    // Trunk: a few offset segments leaning slightly.
    let seg = 5
    for i in 0..<seg {
        let t = CGFloat(i) / CGFloat(seg), lean = t * t * 0.18
        box(x - 0.05 + lean, x + 0.05 + lean, h * t, h * (t + 1 / CGFloat(seg)) + 0.01, z - 0.05, z + 0.05,
            Color(0xa47b52).shade(i % 2 == 0 ? 1.0 : 0.9))
    }
    let top = P(x + 0.18, h, z)
    let leaves: [(CGFloat, CGFloat)] = [(200, 0.95), (160, 1.0), (120, 0.85), (60, 0.85), (20, 1.0), (-20, 0.95), (-60, 0.8), (250, 0.8)]
    for (n, (deg, k)) in leaves.enumerated() {
        let a = deg * .pi / 180, len = unit * 0.62 * k
        let tip = CGPoint(x: top.x + cos(a) * len, y: top.y + sin(a) * len * 0.55 - len * 0.35)
        let mid = CGPoint(x: (top.x + tip.x) / 2, y: (top.y + tip.y) / 2 + len * 0.18)
        let nx = -(tip.y - top.y), ny = tip.x - top.x, nl = max(1, sqrt(nx * nx + ny * ny))
        let w = len * 0.13
        poly([top, CGPoint(x: mid.x + nx / nl * w, y: mid.y + ny / nl * w), tip,
              CGPoint(x: mid.x - nx / nl * w * 0.4, y: mid.y - ny / nl * w * 0.4)],
             Color(0x4aa35e).shade(n % 2 == 0 ? 1.0 : 0.82))
    }
}

func cloud(_ x: CGFloat, _ y: CGFloat, _ s: CGFloat) {
    ctx.setFillColor(Color(0xffffff, 0.82).cg)
    for (dx, dy, r) in [(CGFloat(-0.9), CGFloat(0), CGFloat(0.55)), (0, 0.25, 0.75), (0.85, 0.05, 0.55), (0.3, -0.1, 0.6)] {
        ctx.fillEllipse(in: CGRect(x: x + (dx - r) * s, y: y + (dy - r) * s, width: 2 * r * s, height: 2 * r * s))
    }
    ctx.fill(CGRect(x: x - 0.9 * s, y: y - 0.55 * s, width: 1.75 * s, height: 0.5 * s))
}

func drawIcon() {
    let frame = CGRect(x: 100, y: 100, width: 824, height: 824)
    let shape = CGPath(roundedRect: frame, cornerWidth: 185, cornerHeight: 185, transform: nil)

    // Soft drop shadow under the rounded square.
    ctx.saveGState()
    ctx.setShadow(offset: CGSize(width: 0, height: -12), blur: 28, color: Color(0x000000, 0.28).cg)
    ctx.addPath(shape); ctx.setFillColor(Color(0x8ec5e8).cg); ctx.fillPath()
    ctx.restoreGState()

    ctx.saveGState()
    ctx.addPath(shape); ctx.clip()
    let sky = CGGradient(colorsSpace: CGColorSpace(name: CGColorSpace.sRGB)!,
                         colors: [Color(0x7fbde6).cg, Color(0xc9e3f0).cg, Color(0xf3e6cf).cg] as CFArray,
                         locations: [0, 0.55, 1])!
    ctx.drawLinearGradient(sky, start: CGPoint(x: 0, y: 924), end: CGPoint(x: 0, y: 100), options: [])
    cloud(265, 800, 44)
    cloud(760, 850, 30)

    // Ground tile (grass on earth) and the path to the door.
    box(-2.05, 2.05, -0.28, 0, -1.75, 1.75, Color(0xb88a5c), top: Color(0x8fcf7e))
    poly([P(-0.32, 0.002, 1.02), P(0.32, 0.002, 1.02), P(0.32, 0.002, 1.75), P(-0.32, 0.002, 1.75)], Color(0xe9e2d2))
    // Shadow of the building on the grass.
    poly([P(-1.3, 0.003, 1.05), P(1.55, 0.003, 1.05), P(1.95, 0.003, 0.6), P(1.95, 0.003, -1.1), P(1.36, 0.003, -1.05)],
         Color(0x2e5a2a, 0.18))

    let x0: CGFloat = -1.3, x1: CGFloat = 1.3, z0: CGFloat = -1.0, z1: CGFloat = 1.0
    box(x0 - 0.06, x1 + 0.06, 0, 0.12, z0 - 0.06, z1 + 0.06, Color(0xd8d2c4))   // plinth

    // Floors, bottom to top: lobby, Expanse (San Diego stucco), Bouchet (New England brick), HQ (lamps on).
    let floors: [(wall: Color, glass: Color)] = [
        (Color(0xf0e8d6), Color(0xa9d6f2)),
        (Color(0xe7a676), Color(0xc4e6f8)),
        (Color(0xb3513b), Color(0xcfe8f7)),
        (Color(0x2c3a55), Color(0xffd27a)),
    ]
    let h: CGFloat = 0.72, slab: CGFloat = 0.07
    var y: CGFloat = 0.12
    for (i, f) in floors.enumerated() {
        box(x0, x1, y, y + h, z0, z1, f.wall)
        let lit = i == 3
        if i == 0 {
            // Lobby: tall glass on both faces and a double door facing the path.
            for (u0, u1) in [(-1.18, -0.42), (0.42, 1.18)] as [(CGFloat, CGFloat)] {
                paneLeft(z1, u0, u1, y + 0.1, y + h - 0.1, f.glass.shade(0.95))
            }
            paneLeft(z1, -0.28, 0.28, y, y + h - 0.16, Color(0x3d5a78))
            poly([P(-0.005, y, z1), P(0.005, y, z1), P(0.005, y + h - 0.16, z1), P(-0.005, y + h - 0.16, z1)],
                 Color(0xdfe7ef))
            poly([P(-0.42, y + h - 0.08, z1 + 0.2), P(0.42, y + h - 0.08, z1 + 0.2), P(0.42, y + h - 0.04, z1),
                  P(-0.42, y + h - 0.04, z1)], Color(0xd9a93b))                     // gold awning
            for (w0, w1) in [(-0.85, -0.45), (0.45, 0.85)] as [(CGFloat, CGFloat)] {
                paneRight(x1, w0, w1, y + 0.1, y + h - 0.1, f.glass.shade(0.78))
            }
        } else {
            let n = 4, span = x1 - x0, cell = span / CGFloat(n)
            for k in 0..<n {
                let u0 = x0 + cell * CGFloat(k) + cell * 0.2, u1 = u0 + cell * 0.6
                paneLeft(z1, u0, u1, y + 0.17, y + h - 0.13, lit && k == 2 ? Color(0xfff0c2) : f.glass, shine: !lit)
            }
            for k in 0..<3 {
                let cellz = (z1 - z0) / 3, w0 = z0 + cellz * CGFloat(k) + cellz * 0.22, w1 = w0 + cellz * 0.56
                paneRight(x1, w0, w1, y + 0.17, y + h - 0.13, lit ? f.glass.shade(0.92) : f.glass.shade(0.76))
            }
        }
        y += h
        box(x0 - 0.05, x1 + 0.05, y, y + slab, z0 - 0.05, z1 + 0.05, lit ? Color(0xd9a93b) : Color(0xf6f3ec),
            top: lit ? Color(0xece7dc) : nil)                                        // roof: gold trim, stone top
        y += slab
    }

    // Roof details: an AC unit and the gold lamp from the owner's desk, blown up into a beacon.
    box(-0.95, -0.35, y, y + 0.2, -0.75, -0.3, Color(0xb9c0c9))
    box(0.35, 0.95, y, y + 0.06, -0.55, 0.45, Color(0x3a4a66), top: Color(0x4d6b93))   // solar panel
    let glowAt = P(-0.2, y + 0.55, 0.35)
    let glow = CGGradient(colorsSpace: CGColorSpace(name: CGColorSpace.sRGB)!,
                          colors: [Color(0xffe39a, 0.85).cg, Color(0xffe39a, 0).cg] as CFArray, locations: [0, 1])!
    ctx.drawRadialGradient(glow, startCenter: glowAt, startRadius: 0, endCenter: glowAt, endRadius: 70, options: [])
    box(-0.26, -0.14, y, y + 0.42, 0.29, 0.41, Color(0x5b6475))
    box(-0.3, -0.1, y + 0.42, y + 0.56, 0.25, 0.45, Color(0xffd27a), top: Color(0xfff0c2))

    // Glass elevator on the right face, with its car between floors.
    let ex0 = x1 + 0.02, ex1 = x1 + 0.36, ez0: CGFloat = -0.32, ez1: CGFloat = 0.24, top = y + 0.28
    box(ex0 + 0.04, ex1 - 0.04, 1.62, 2.02, ez0 + 0.05, ez1 - 0.05, Color(0xe0b04a))
    poly([P(ex0, 0.12, ez1), P(ex1, 0.12, ez1), P(ex1, top, ez1), P(ex0, top, ez1)], Color(0x9fe3ff, 0.32))
    poly([P(ex1, 0.12, ez1), P(ex1, 0.12, ez0), P(ex1, top, ez0), P(ex1, top, ez1)], Color(0x7fcdf0, 0.36))
    poly([P(ex0, top, ez0), P(ex1, top, ez0), P(ex1, top, ez1), P(ex0, top, ez1)], Color(0xe6f7ff, 0.9))
    ctx.setStrokeColor(Color(0xffffff, 0.85).cg); ctx.setLineWidth(3)
    for (a, b) in [(P(ex1, 0.12, ez1), P(ex1, top, ez1)), (P(ex0, 0.12, ez1), P(ex0, top, ez1)),
                   (P(ex1, 0.12, ez0), P(ex1, top, ez0))] {
        ctx.move(to: a); ctx.addLine(to: b)
    }
    ctx.strokePath()

    pine(-1.62, 1.3, 1.25)
    box(0.62, 0.98, 0, 0.2, 1.3, 1.52, Color(0x55a866))                              // shrub by the path
    palm(1.72, -1.3, 1.75)
    ctx.restoreGState()

    // Hairline rim so the icon holds its edge on light backgrounds.
    ctx.addPath(shape); ctx.setStrokeColor(Color(0x000000, 0.08).cg); ctx.setLineWidth(2); ctx.strokePath()
}

func render(_ px: Int, to url: URL) {
    ctx = CGContext(data: nil, width: px, height: px, bitsPerComponent: 8, bytesPerRow: 0,
                    space: CGColorSpace(name: CGColorSpace.sRGB)!,
                    bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
    ctx.setShouldAntialias(true)
    ctx.interpolationQuality = .high
    ctx.scaleBy(x: CGFloat(px) / 1024, y: CGFloat(px) / 1024)
    drawIcon()
    let dest = CGImageDestinationCreateWithURL(url as CFURL, "public.png" as CFString, 1, nil)!
    CGImageDestinationAddImage(dest, ctx.makeImage()!, nil)
    CGImageDestinationFinalize(dest)
}

let out = URL(fileURLWithPath: CommandLine.arguments.count > 1 ? CommandLine.arguments[1] : "AppIcon.iconset")
try? FileManager.default.createDirectory(at: out, withIntermediateDirectories: true)
for base in [16, 32, 128, 256, 512] {
    render(base, to: out.appendingPathComponent("icon_\(base)x\(base).png"))
    render(base * 2, to: out.appendingPathComponent("icon_\(base)x\(base)@2x.png"))
}
