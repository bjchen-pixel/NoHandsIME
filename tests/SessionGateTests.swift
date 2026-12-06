import Foundation
@main
struct SessionGateTests {
    static func main() {
        var gate = SessionGate()
        let cancelled = gate.begin()
        gate.cancel()
        let newer = gate.begin()
        precondition(!gate.accept(cancelled), "Cancelled response must not be accepted")
        precondition(!gate.canDeliver(cancelled), "Old text cannot paste into a new session")
        precondition(gate.accept(newer))
        precondition(!gate.accept(newer), "Duplicate callbacks must not deliver twice")
        precondition(gate.canDeliver(newer))
        _ = gate.begin()
        precondition(!gate.canDeliver(newer), "Delayed paste must stop when a new recording starts")
        gate.cancel()
        precondition(!gate.canDeliver(newer))
        print("✓ Cancelled, stale and duplicate callbacks are rejected; new recording blocks delayed paste")
    }
}
