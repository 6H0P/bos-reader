// Turns the icon drawing into a PNG. Usage: icon <drawing.svg> <size> <file.png>
import Cocoa
let n = Int(CommandLine.arguments[2])!
guard let drawing = NSImage(contentsOfFile: CommandLine.arguments[1]) else { fatalError("Can't read the icon drawing") }
let rep = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: n, pixelsHigh: n, bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false, colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
let context = NSGraphicsContext(bitmapImageRep: rep)!
context.imageInterpolation = .high
NSGraphicsContext.current = context
drawing.draw(in: NSRect(x: 0, y: 0, width: n, height: n))
try! rep.representation(using: .png, properties: [:])!.write(to: URL(fileURLWithPath: CommandLine.arguments[3]))
