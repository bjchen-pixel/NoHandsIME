import Cocoa

private final class TestDelegate: AppDelegate {
    var starts = 0
    var stops = 0
    override func startRecording() { starts += 1;isRecording = true }
    override func stopRecordingAndTranscribe() { stops += 1;isRecording = false }
}

func runHotkeyAdapterTests() {
    _ = NSApplication.shared
    let app = TestDelegate()
    func send(_ code:UInt16,_ type:CGEventType,_ flags:UInt64 = 0,_ repeated:Bool = false) -> Bool {
        let event = CGEvent(source:nil)!
        event.type = type
        event.setIntegerValueField(.keyboardEventKeycode,value:Int64(code))
        event.setIntegerValueField(.keyboardEventAutorepeat,value:repeated ? 1 : 0)
        event.flags = CGEventFlags(rawValue:flags)
        return app.handleKeyEvent(type:type,event:event)
    }
    func drain() { RunLoop.main.run(until:Date().addingTimeInterval(0.03)) }
    app.shortcut = .defaultBinding;app.activationMode = .toggle
    precondition(send(100,.keyDown));precondition(send(100,.keyUp));drain()
    precondition(app.starts == 1 && app.stops == 0 && app.isRecording,"A first short tap must leave recording active")
    precondition(send(100,.keyDown));precondition(send(100,.keyDown,0,true));precondition(send(100,.keyUp));drain()
    precondition(app.starts == 1 && app.stops == 1 && !app.isRecording,"Next tap stops once, autorepeat ignored")
    app.keyState.reset();app.hardwareKeyDown=false;app.activationMode = .hold
    precondition(send(100,.keyDown));drain();precondition(app.isRecording)
    precondition(send(100,.keyUp));drain();precondition(!app.isRecording && app.stops == 2)
    app.shortcut = KeyBinding(keyCode:62,modifiers:0,keyLabel:"右 Control")
    app.activationMode = .toggle;app.keyState.reset();app.hardwareKeyDown=false
    let starts=app.starts
    _ = send(59,.flagsChanged,0x40001);drain();precondition(app.starts == starts,"Left Control must not trigger right binding")
    _ = send(62,.flagsChanged,0x42001);drain();precondition(app.starts == starts+1)
    _ = send(62,.flagsChanged,0x40001);drain();precondition(app.isRecording && !app.hardwareKeyDown,"Right key-up detected while left remains held")
    _ = send(62,.flagsChanged,0x42001);drain();precondition(!app.isRecording)
    _ = send(62,.flagsChanged,0x40001);drain()
    app.shortcut=KeyBinding(keyCode:49,modifiers:0xC0000,keyLabel:"Space")
    app.activationMode = .hold;app.keyState.reset();app.hardwareKeyDown=false
    precondition(!send(49,.keyDown));precondition(!send(49,.keyUp),"Ordinary key-up must not be swallowed")
    precondition(send(49,.keyDown,0xC0000));drain();precondition(app.isRecording)
    precondition(send(49,.keyUp,0));drain();precondition(!app.isRecording,"Releasing modifiers first must not strand hold recording")
    print("✓ Real CGEvent adapter: first tap, duplicate/repeat, hold, right/left Control, chord release and unrelated typing passed")
}
