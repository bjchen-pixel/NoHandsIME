import Foundation
@main
struct DeliveryRouteTests {
    static func main() {
        for id in ["com.apple.Notes", "com.apple.Terminal", "com.apple.TextEdit", "com.apple.mail"] {
            precondition(DeliveryRoute.firstChoice(bundleIdentifier: id) == .pasteFirst, id)
        }
        for id in ["com.apple.Safari", "com.apple.SafariTechnologyPreview", "com.microsoft.VSCode",
                   "com.google.antigravity-ide", "com.google.Chrome", "", "applesauce", "com.applesauce.x"] {
            precondition(DeliveryRoute.firstChoice(bundleIdentifier: id) == .imkFirst, id)
        }
        precondition(DeliveryRoute.firstChoice(bundleIdentifier: nil) == .imkFirst)
        print("✓ Native Apple apps route paste-first; Safari, third-party, empty and unknown route IMK-first")
    }
}
