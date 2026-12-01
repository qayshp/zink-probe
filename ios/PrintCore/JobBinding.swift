import Foundation

/// Immutable persisted draft metadata. Saving a binding never authorizes printing.
struct JobBinding: Codable, Equatable, Identifiable, Sendable {
    struct Settings: Codable, Equatable, Sendable {
        let layout: String
        let quality: Int
        var valid: Bool { ["Borderless","Fit","Preserve edges"].contains(layout) && [90,95,100].contains(quality) }
    }
    let id: UUID
    let device: String
    let firmware: String
    let digest: String
    let byteCount: Int
    let sampling: String
    let settings: Settings
    let checkedAt: Date
    let schema: Int
    var valid: Bool {
        schema == 1 && device.count == 32 && device.allSatisfy { "0123456789abcdef".contains($0) }
            && !firmware.isEmpty && digest.count == 64 && digest.allSatisfy { "0123456789abcdef".contains($0) }
            && (4...16*1024*1024).contains(byteCount) && ["4:4:4","4:2:2","4:2:0"].contains(sampling)
            && settings.valid && checkedAt.timeIntervalSince1970.isFinite
    }
}

/// Ephemeral eligibility to show one confirmation. The journal still grants
/// authorization only after the user confirms and the coordinator checks again.
struct SavedPrintDestination: Equatable {
    enum Connection: Equatable { case accessory(Int), simulator }
    static let validity: TimeInterval = 60
    let binding: JobBinding
    let connection: Connection
    let displayName: String
    private let checkedUptime: TimeInterval

    init?(binding: JobBinding, printer: VerifiedPrinter, connection: Connection, displayName: String) {
        guard binding.device == printer.deviceID, binding.firmware == printer.firmware else { return nil }
        self.binding = binding
        self.connection = connection
        self.displayName = displayName
        checkedUptime = printer.uptime
    }

    func isCurrent(for binding: JobBinding, on connections: [Connection], now: TimeInterval) -> Bool {
        self.binding == binding && now >= checkedUptime && now-checkedUptime < Self.validity && connections.contains(connection)
    }

    static let unavailable = "No saved printer connection is available. Wake the Select and connect it in Select Probe or iPhone Bluetooth Settings. Close any connection test there, then reopen the saved draft and check again."

    static func guidance(for refusal: ReadOnlyPreflight.ReadinessRefusal) -> String {
        switch refusal {
        case .paused:
            return "The printer is paused. Check its status in Select Probe and resume it before checking again."
        case .batteryOrPower:
            return "Charge the printer to at least 30%, check that it is powered on, then check again."
        case .queuedJobs:
            return "The printer already has a job queued. Wait for that job to finish, then check again."
        case .printerStatus(let flags, let state, let currentJob, let queue, let battery, let power):
            var actions: [String] = []
            if flags & ~1 != 0 { actions.append("Check the printer status in Select Probe and clear any printer alerts.") }
            if flags & 1 != 0 {
                actions.append("The printer needs clock sync. Open Select Probe and use ‘Sync clock, verify, then preflight’.")
            }
            if state != 1 || currentJob != 0 || queue != 1 { actions.append("Wait for the printer and its queue to become idle.") }
            if battery < 30 || ![1,2].contains(power) { actions.append(guidance(for:.batteryOrPower)) }
            actions.append("Return to the saved draft and check again.")
            return actions.joined(separator:" ")
        }
    }
}
