import SwiftUI
import UIKit
import UserNotifications

/// Where a tapped notification wants to go. The app watches it and opens Suggested on that parlay.
@Observable
final class Inbox {
    static let shared = Inbox()
    var openSlip: String?
}

/// Notifications: asks permission once, hands the Mac this phone's device token (so it can
/// push IKB slips), and routes a tapped notification to its slip.
final class AppDelegate: NSObject, UIApplicationDelegate, UNUserNotificationCenterDelegate {
    func application(_ application: UIApplication,
                     didFinishLaunchingWithOptions launchOptions: [UIApplication.LaunchOptionsKey: Any]? = nil) -> Bool {
        UNUserNotificationCenter.current().delegate = self
        #if DEBUG
        // Screenshot runs in the simulator launch with this, so the permission alert stays out of the shot
        if ProcessInfo.processInfo.arguments.contains("-noNotificationPrompt") { return true }
        #endif
        Task {
            let center = UNUserNotificationCenter.current()
            let allowed = (try? await center.requestAuthorization(options: [.alert, .sound, .badge])) ?? false
            if allowed { application.registerForRemoteNotifications() }
        }
        return true
    }

    func application(_ application: UIApplication, didRegisterForRemoteNotificationsWithDeviceToken deviceToken: Data) {
        let token = deviceToken.map { String(format: "%02x", $0) }.joined()
        Task { _ = try? await API.post("/api/push-token", PushToken(token: token, environment: Self.environment), as: Acknowledged.self) }
    }

    // These two use the completion-handler forms on purpose. The `async` forms run off the main
    // thread, so iOS gets the "done" back on a background thread, and UIKit aborts the app
    // (it updates the app switcher's snapshot right then, which must happen on the main thread).

    /// A parlay that arrives while you're in the app still shows as a banner.
    nonisolated func userNotificationCenter(_ center: UNUserNotificationCenter, willPresent notification: UNNotification,
                                            withCompletionHandler done: @escaping @Sendable (UNNotificationPresentationOptions) -> Void) {
        DispatchQueue.main.async { done([.banner, .sound]) }
    }

    /// A tapped notification opens its parlay.
    nonisolated func userNotificationCenter(_ center: UNUserNotificationCenter, didReceive response: UNNotificationResponse,
                                            withCompletionHandler done: @escaping @Sendable () -> Void) {
        let slip = response.notification.request.content.userInfo["slip"] as? String
        DispatchQueue.main.async {
            Inbox.shared.openSlip = slip
            done()
        }
    }

    /// Xcode installs development builds, whose pushes go through Apple's sandbox.
    static var environment: String {
        #if DEBUG
        "sandbox"
        #else
        "production"
        #endif
    }
}

nonisolated struct PushToken: Encodable {
    let token: String
    let environment: String
}

nonisolated struct Acknowledged: Decodable {
    let ok: Bool
}
