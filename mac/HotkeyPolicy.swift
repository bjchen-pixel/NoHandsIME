import Foundation

enum ActivationMode: String, CaseIterable {
    case toggle, hold
    var title: String { self == .toggle ? "按一下開始，再按一下停止" : "按住說話，放開送出" }
}

struct KeyBinding: Codable, Equatable {
    let keyCode: UInt16
    let modifiers: UInt64
    let keyLabel: String
    static let standardModifierMask: UInt64 = 0x001E0000
    static let defaultBinding = KeyBinding(keyCode: 100, modifiers: 0, keyLabel: "F8")
    // Device-specific flags from macOS SDK IOKit/hidsystem/IOLLEvent.h.
    static let physicalModifierMasks: [UInt16: UInt64] = [59: 0x1, 62: 0x2000, 56: 0x2, 60: 0x4, 55: 0x8, 54: 0x10, 58: 0x20, 61: 0x40, 63: 0x800000]
    static let aggregateModifierMasks: [UInt16: UInt64] = [59: 0x40000, 62: 0x40000, 56: 0x20000, 60: 0x20000, 55: 0x100000, 54: 0x100000, 58: 0x80000, 61: 0x80000, 63: 0]
    static let modifierLabels: [UInt16: String] = [59: "左 Control", 62: "右 Control", 56: "左 Shift", 60: "右 Shift", 55: "左 Command", 54: "右 Command", 58: "左 Option", 61: "右 Option", 63: "Fn"]
    static let functionLabels: [UInt16: String] = [122:"F1",120:"F2",99:"F3",118:"F4",96:"F5",97:"F6",98:"F7",100:"F8",101:"F9",109:"F10",103:"F11",111:"F12",105:"F13",107:"F14",113:"F15",106:"F16",64:"F17",79:"F18",80:"F19",90:"F20"]
    // Shortcuts bind physical keycodes. Show ANSI key labels even when a Chinese IME is active.
    static let physicalKeyLabels: [UInt16: String] = [0:"A",1:"S",2:"D",3:"F",4:"H",5:"G",6:"Z",7:"X",8:"C",9:"V",11:"B",12:"Q",13:"W",14:"E",15:"R",16:"Y",17:"T",18:"1",19:"2",20:"3",21:"4",22:"6",23:"5",24:"=",25:"9",26:"7",27:"-",28:"8",29:"0",30:"]",31:"O",32:"U",33:"[",34:"I",35:"P",36:"Return",37:"L",38:"J",39:"'",40:"K",41:";",42:"\\",43:",",44:"/",45:"N",46:"M",47:".",48:"Tab",49:"Space",50:"`",51:"Delete",123:"←",124:"→",125:"↓",126:"↑"]
    static let presets: [KeyBinding] = [defaultBinding, KeyBinding(keyCode:101,modifiers:0,keyLabel:"F9"),KeyBinding(keyCode:109,modifiers:0,keyLabel:"F10"),KeyBinding(keyCode:61,modifiers:0,keyLabel:"右 Option"),KeyBinding(keyCode:58,modifiers:0,keyLabel:"左 Option"),KeyBinding(keyCode:62,modifiers:0,keyLabel:"右 Control"),KeyBinding(keyCode:59,modifiers:0,keyLabel:"左 Control")]
    var isModifierOnly: Bool { Self.physicalModifierMasks[keyCode] != nil }
    var isValid: Bool {
        guard keyCode <= 126, keyCode != 53, keyCode != 57, !keyLabel.isEmpty, keyLabel.count <= 40,
              modifiers & ~Self.standardModifierMask == 0 else { return false }
        if isModifierOnly { return modifiers == 0 }
        return Self.functionLabels[keyCode] != nil || modifiers & 0x1C0000 != 0
    }
    var display: String {
        if isModifierOnly { return Self.modifierLabels[keyCode] ?? keyLabel }
        let symbols: [(UInt64,String)] = [(0x40000,"⌃"),(0x80000,"⌥"),(0x20000,"⇧"),(0x100000,"⌘")]
        return symbols.filter { modifiers & $0.0 != 0 }.map { $0.1 }.joined() + keyLabel
    }
    func matchesPress(keyCode: UInt16, flags: UInt64) -> Bool {
        guard self.keyCode == keyCode else { return false }
        if isModifierOnly {
            let others = flags & Self.standardModifierMask & ~(Self.aggregateModifierMasks[keyCode] ?? 0)
            return isPhysicallyDown(flags: flags) && others == 0
        }
        return flags & Self.standardModifierMask == modifiers
    }
    func isPhysicallyDown(flags: UInt64) -> Bool {
        guard let mask = Self.physicalModifierMasks[keyCode] else { return false }
        return flags & mask != 0
    }
}

enum RecordingKeyAction: Equatable { case start, stop }

/// Explicit modes, paired press/release edges, no duration heuristic or key-repeat toggles.
struct RecordingHotkeyState {
    private(set) var isDown = false
    private var startedByHold = false
    mutating func reset() { isDown = false; startedByHold = false }
    mutating func handle(down: Bool, repeated: Bool = false, recording: Bool, busy: Bool, mode: ActivationMode) -> RecordingKeyAction? {
        if repeated { return nil }
        if down {
            guard !isDown else { return nil }
            isDown = true
            guard !busy else { return nil }
            if recording { return .stop }
            startedByHold = mode == .hold
            return .start
        }
        guard isDown else { return nil }
        isDown = false
        let shouldStop = mode == .hold && startedByHold && recording
        startedByHold = false
        return shouldStop ? .stop : nil
    }
}
