import Foundation
import UIKit

/// Talks to the parlay server on your Mac, over Tailscale: reads, plus the bet steps the server
/// allows the phone (price, place, cancel; see app/phone.py).
nonisolated enum API {
    enum Failure: LocalizedError {
        case unreachable, refused, server(Int)
        /// The server's own words ("No market maker quoted this combo…"). `retry`: a fresh price may work.
        case message(String, retry: Bool)

        var errorDescription: String? {
            switch self {
            case .unreachable: "Can't reach your Mac. Check that it's awake, Tailscale is on here, and ./parlay is running."
            case .refused: "Your Mac refused this phone's token. Run ./parlay phone, then ios/configure, and reinstall."
            case .server(let code): "Your Mac's server had a problem (\(code)). It'll retry."
            case .message(let text, _): text
            }
        }

        var retry: Bool {
            if case .message(_, let retry) = self { return retry }
            return false
        }
    }

    /// Every reply with an "error" field is a failure, whatever its status (a preview with no maker is a 200).
    private struct ErrorBody: Decodable {
        let error: String?
        let retry: Bool?
    }

    private static let session: URLSession = {
        let config = URLSessionConfiguration.ephemeral
        config.timeoutIntervalForRequest = 12
        config.waitsForConnectivity = false
        return URLSession(configuration: config)
    }()

    static func get<T: Decodable>(_ path: String, as type: T.Type = T.self) async throws -> T {
        try await send(request(path), as: type)
    }

    /// Pricing a big parlay takes makers several seconds, so posts wait longer than reads.
    static func post<T: Decodable>(_ path: String, _ body: some Encodable, as type: T.Type = T.self) async throws -> T {
        var r = request(path)
        r.httpMethod = "POST"
        r.timeoutInterval = 30
        r.setValue("application/json", forHTTPHeaderField: "Content-Type")
        r.httpBody = try JSONEncoder().encode(body)
        return try await send(r, as: type)
    }

    /// An image the Mac serves (or redirects to), e.g. a headshot. nil if there's none.
    static func image(_ path: String) async -> UIImage? {
        guard let (data, response) = try? await session.data(for: request(path)),
              (response as? HTTPURLResponse)?.statusCode == 200 else { return nil }
        return UIImage(data: data)
    }

    private static func request(_ path: String) -> URLRequest {
        var request = URLRequest(url: URL(string: Secrets.server + path)!)
        request.setValue("Bearer \(Secrets.token)", forHTTPHeaderField: "Authorization")
        return request
    }

    private static func send<T: Decodable>(_ request: URLRequest, as type: T.Type) async throws -> T {
        let data: Data, response: URLResponse
        do {
            (data, response) = try await session.data(for: request)
        } catch {
            throw Failure.unreachable
        }
        let code = (response as? HTTPURLResponse)?.statusCode ?? 0
        if code == 403 { throw Failure.refused }
        if let e = try? JSONDecoder().decode(ErrorBody.self, from: data), let text = e.error {
            throw Failure.message(text, retry: e.retry ?? false)
        }
        guard code == 200 else { throw Failure.server(code) }
        return try JSONDecoder().decode(T.self, from: data)
    }
}
