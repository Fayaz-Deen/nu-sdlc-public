// nu-sdlc-keychain: keeps a human's authorization key (the PBKDF2 output human._derive makes, never
// the passphrase) in the login keychain, and makes check values with it after Touch ID or the device
// password. It never prints or returns the key. nu_sdlc/keychain.py builds it with /usr/bin/swiftc and
// signs it ad hoc with the hardened runtime (no DYLD_* injection, no debugger attach).
//
//   store  <service> <account>   the 32-byte key on stdin; replaces an item already there
//   mac    <service> <account>   a session of JSON lines on stdin, one answer line per request:
//     1. {"sign": [{"action", "scope", "by"}] (0 or 1 entries), "display": "..." (optional, never shown)}
//        The prompt is built here from `sign` alone; then Touch ID; then {"keycheck": <hex>}, the check
//        value of the fixed text below, which keychain.py compares with the human store.
//     2..4. {"messages": [...]}  ->  {"results": [...]}, one per message:
//        {"kind": "auth", "action", "scope", "by", "nonce", "ts", "prefix"}  the check value (hex) of a
//            new authorization: only the one `sign` named, once
//        {"kind": "checkpoint", "repo", "length", "sha256"}  the check value of a ledger checkpoint
//        either one with "mac": <hex>  "ok" or "bad": an earlier check value is checked, never made
//   delete <service> <account>
//
// Exit: 0 ok, 1 a refused request or usage, 2 cancelled or failed authentication, 3 not found, 4 other.
//
// Why the file-based login keychain and an LAContext gate, not an item with a `.userPresence` access
// control: that control exists only in the data-protection keychain, which needs a
// keychain-access-groups entitlement and so a provisioning profile; an unsigned or ad-hoc signed tool
// gets errSecMissingEntitlement (-34018). The item is guarded by its keychain ACL instead: only this
// exact binary (its code hash) reads it without an OS dialog, and this binary reads it only after
// LocalAuthentication says the owner is present. docs/security/KEYCHAIN-TOUCH-ID.md.

import CryptoKit
import Foundation
import LocalAuthentication
import Security

let maxLine = 1 << 20        // bytes in one request line
let maxMessages = 1000       // messages in one run
let maxRequests = 4          // the opening line, then: own audit, the new authorization, the checkpoint
let keyCheck = "nu-sdlc keychain key check"     // human.KEYCHECK

func fail(_ code: Int32, _ message: String) -> Never {
    FileHandle.standardError.write(Data("nu-sdlc-keychain: \(message)\n".utf8))
    exit(code)
}

func refuse(_ message: String) -> Never { fail(1, "refused: \(message)") }

#if NU_SDLC_TEST_KEYSTORE
// Test build only (`swiftc -D NU_SDLC_TEST_KEYSTORE`, nu_sdlc/tests/test_human_keychain.py): a folder
// stands in for the keychain and an environment variable for Touch ID. keychain.py never builds it.
let testDir: String = {
    guard let d = ProcessInfo.processInfo.environment["NU_SDLC_KEYCHAIN_TEST_DIR"] else { fail(4, "no test folder") }
    return d
}()

func appendLog(_ file: String, _ text: String) {
    let path = "\(testDir)/\(file)"
    if !FileManager.default.fileExists(atPath: path) { FileManager.default.createFile(atPath: path, contents: nil) }
    guard let h = FileHandle(forWritingAtPath: path) else { fail(4, "cannot log") }
    h.seekToEndOfFile(); h.write(Data((text + "\n").utf8)); h.closeFile()
}

func itemPath(_ service: String, _ account: String) -> String { "\(testDir)/item-\(service)-\(account)" }
func storeKey(_ service: String, _ account: String, _ key: Data) {
    if !FileManager.default.createFile(atPath: itemPath(service, account), contents: key) { fail(4, "cannot store") }
}
func keyExists(_ service: String, _ account: String) -> Bool { FileManager.default.fileExists(atPath: itemPath(service, account)) }
func loadKey(_ service: String, _ account: String) -> Data {
    guard let d = FileManager.default.contents(atPath: itemPath(service, account)) else { fail(3, "no item for \(account)") }
    return d
}
func removeKey(_ service: String, _ account: String) {
    if !keyExists(service, account) { fail(3, "no item for \(account)") }
    try? FileManager.default.removeItem(atPath: itemPath(service, account))
}
func ownerIsPresent(_ reason: String) async {
    appendLog("reasons.log", reason)
    if ProcessInfo.processInfo.environment["NU_SDLC_KEYCHAIN_TEST_ANSWER"] != "approve" {
        fail(2, "authentication failed or was cancelled (test)")
    }
}
#else
func describe(_ status: OSStatus) -> String {
    (SecCopyErrorMessageString(status, nil) as String?) ?? "OSStatus \(status)"
}

func item(_ service: String, _ account: String) -> [String: Any] {
    [kSecClass as String: kSecClassGenericPassword,
     kSecAttrService as String: service,
     kSecAttrAccount as String: account,
     kSecUseDataProtectionKeychain as String: false]
}

func storeKey(_ service: String, _ account: String, _ key: Data) {
    let gone = SecItemDelete(item(service, account) as CFDictionary)
    if gone != errSecSuccess && gone != errSecItemNotFound { fail(4, "cannot replace the item: \(describe(gone))") }
    var add = item(service, account)
    add[kSecValueData as String] = key
    add[kSecAttrLabel as String] = "\(service) (\(account))"
    add[kSecAttrDescription as String] = "nu-sdlc human authorization key"
    let status = SecItemAdd(add as CFDictionary, nil)   // default access: only this binary is trusted
    if status != errSecSuccess { fail(4, "cannot store: \(describe(status))") }
}

func keyExists(_ service: String, _ account: String) -> Bool {
    var probe = item(service, account)                   // attributes only: no secret, no prompt
    probe[kSecReturnAttributes as String] = true
    var found: CFTypeRef?
    let status = SecItemCopyMatching(probe as CFDictionary, &found)
    if status == errSecItemNotFound { return false }
    if status != errSecSuccess { fail(4, "cannot look up the item: \(describe(status))") }
    return true
}

func loadKey(_ service: String, _ account: String) -> Data {
    var query = item(service, account)
    query[kSecReturnData as String] = true
    var out: CFTypeRef?
    let status = SecItemCopyMatching(query as CFDictionary, &out)
    if status == errSecUserCanceled || status == errSecAuthFailed { fail(2, "the keychain refused: \(describe(status))") }
    if status == errSecItemNotFound { fail(3, "no item for \(account)") }
    guard status == errSecSuccess, let data = out as? Data else { fail(4, "cannot read: \(describe(status))") }
    return data
}

func removeKey(_ service: String, _ account: String) {
    let status = SecItemDelete(item(service, account) as CFDictionary)
    if status == errSecItemNotFound { fail(3, "no item for \(account)") }
    if status != errSecSuccess { fail(4, "cannot delete: \(describe(status))") }
}

func ownerIsPresent(_ reason: String) async {
    let context = LAContext()
    var why: NSError?
    guard context.canEvaluatePolicy(.deviceOwnerAuthentication, error: &why) else {
        fail(4, "this Mac cannot ask for Touch ID or the device password: \(why?.localizedDescription ?? "unknown")")
    }
    do {
        _ = try await context.evaluatePolicy(.deviceOwnerAuthentication, localizedReason: reason)
    } catch {
        fail(2, "authentication failed or was cancelled: \(error.localizedDescription)")
    }
}
#endif

// ---------- the request: exact keys, exact field shapes, bounded sizes ----------

let patterns: [String: Regex<AnyRegexOutput>] = [
    "action": try! Regex("[a-z][a-z-]{0,39}"),
    "by": try! Regex("[A-Za-z0-9][A-Za-z0-9._-]{0,63}"),
    "nonce": try! Regex("[0-9a-f]{16}"),
    "ts": try! Regex("[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z"),
    "prefix": try! Regex("[0-9a-f]{64}"),
    "sha256": try! Regex("[0-9a-f]{64}"),
    "mac": try! Regex("[0-9a-f]{64}"),
    "repo": try! Regex("[0-9a-f]{32}"),
    "length": try! Regex("0|[1-9][0-9]{0,14}"),
]

func exactKeys(_ any: Any, _ required: Set<String>, optional: Set<String> = []) -> [String: Any] {
    guard let o = any as? [String: Any] else { refuse("not a JSON object") }
    let keys = Set(o.keys)
    guard required.isSubset(of: keys), keys.isSubset(of: required.union(optional)) else {
        refuse("fields \(keys.sorted()) are not \(required.sorted()) (optional \(optional.sorted()))")
    }
    return o
}

@MainActor func field(_ o: [String: Any], _ key: String) -> String {
    guard let s = o[key] as? String else { refuse("\(key) is not a string") }
    if key == "scope" || key == "display" {
        // one line of text: no control character (C0, DEL, C1), at most 400 scalars
        let n = s.unicodeScalars.count
        if n == 0 || n > 400 || s.unicodeScalars.contains(where: { $0.value < 0x20 || (0x7f...0x9f).contains($0.value) }) {
            refuse("\(key) is not one line of 1 to 400 printable characters")
        }
        return s
    }
    guard let p = patterns[key], s.wholeMatch(of: p) != nil else { refuse("\(key) is malformed") }
    return s
}

func readRequest() -> [String: Any]? {
    var line = Data()
    while true {
        let c = getchar()
        if c == EOF {
            if line.isEmpty { return nil }
            refuse("a request ends without a newline")
        }
        if c == 10 { break }
        if line.count >= maxLine { refuse("a request line is over \(maxLine) bytes") }
        line.append(UInt8(c))
    }
    guard let any = try? JSONSerialization.jsonObject(with: line), let o = any as? [String: Any] else {
        refuse("a request line is not a JSON object")
    }
    return o
}

func reply(_ o: [String: Any]) {
    guard let d = try? JSONSerialization.data(withJSONObject: o) else { fail(4, "cannot write the answer") }
    FileHandle.standardOutput.write(d + Data("\n".utf8))
}

func hex(_ key: SymmetricKey, _ message: String) -> String {
    HMAC<SHA256>.authenticationCode(for: Data(message.utf8), using: key).map { String(format: "%02x", $0) }.joined()
}

func same(_ a: String, _ b: String) -> Bool {            // both 64 hex digits; constant time
    zip(a.utf8, b.utf8).reduce(UInt8(0)) { $0 | ($1.0 ^ $1.1) } == 0 && a.utf8.count == b.utf8.count
}

struct Intent: Hashable { let action: String, scope: String, by: String }

@MainActor func mac(_ service: String, _ account: String) async {
    guard account.wholeMatch(of: patterns["by"]!) != nil else { refuse("the account is malformed") }
    guard let first = readRequest() else { refuse("no request") }
    let opening = exactKeys(first, ["sign"], optional: ["display"])
    if opening["display"] != nil { _ = field(opening, "display") }   // checked, never shown: the prompt says what is signed
    guard let signs = opening["sign"] as? [Any], signs.count <= 1 else { refuse("sign names at most one authorization") }
    var intents = Set<Intent>()
    for s in signs {
        let o = exactKeys(s, ["action", "scope", "by"])
        let intent = Intent(action: field(o, "action"), scope: field(o, "scope"), by: field(o, "by"))
        if intent.by != account { refuse("an authorization by \(intent.by) is not \(account)'s to make") }
        intents.insert(intent)
    }
    let reason = intents.first.map { "nu-sdlc: authorize \($0.action) \($0.scope) as \($0.by)" }
        ?? "nu-sdlc: check the ledger as \(account)"
    if !keyExists(service, account) { fail(3, "no item for \(account)") }
    await ownerIsPresent(reason)
    let raw = loadKey(service, account)
    guard raw.count == 32 else { fail(4, "the item does not hold a 32-byte key") }
    let key = SymmetricKey(data: raw)
    reply(["keycheck": hex(key, keyCheck)])

    var requests = 1, messages = 0
    while let request = readRequest() {
        requests += 1
        if requests > maxRequests { refuse("more than \(maxRequests) requests") }
        guard let list = exactKeys(request, ["messages"])["messages"] as? [Any] else { refuse("messages is not a list") }
        messages += list.count
        if messages > maxMessages { refuse("more than \(maxMessages) messages") }
        var results: [String] = []
        for any in list {
            guard let kind = (any as? [String: Any])?["kind"] as? String else { refuse("a message has no kind") }
            let text: String
            let o: [String: Any]
            switch kind {
            case "auth":
                o = exactKeys(any, ["kind", "action", "scope", "by", "nonce", "ts", "prefix"], optional: ["mac"])
                let intent = Intent(action: field(o, "action"), scope: field(o, "scope"), by: field(o, "by"))
                if intent.by != account { refuse("an authorization by \(intent.by) is not \(account)'s") }
                if o["mac"] == nil {
                    // a new check value: only for the authorization the prompt showed, once
                    if intents.remove(intent) == nil { refuse("not the authorization the prompt showed") }
                }
                text = [intent.action, intent.scope, intent.by, field(o, "nonce"), field(o, "ts"), field(o, "prefix")]
                    .joined(separator: "|")
            case "checkpoint":
                o = exactKeys(any, ["kind", "repo", "length", "sha256"], optional: ["mac"])
                text = "checkpoint|\(field(o, "repo"))|\(field(o, "length"))|\(field(o, "sha256"))"
            default:
                refuse("unknown kind \(kind)")
            }
            let made = hex(key, text)
            results.append(o["mac"] == nil ? made : (same(made, field(o, "mac")) ? "ok" : "bad"))
        }
        reply(["results": results])
    }
}

func store(_ service: String, _ account: String) {
    let key = FileHandle.standardInput.readDataToEndOfFile()
    guard key.count == 32 else { refuse("the key on stdin is not 32 bytes; nothing was stored") }
    storeKey(service, account, key)
}

let args = CommandLine.arguments
#if NU_SDLC_TEST_KEYSTORE
appendLog("argv.log", args.dropFirst().joined(separator: "\u{1f}"))
#endif
switch (args.count, args.count > 1 ? args[1] : "") {
case (4, "store"): store(args[2], args[3])
case (4, "mac"): await mac(args[2], args[3])
case (4, "delete"): removeKey(args[2], args[3])
default: fail(1, "usage: store <service> <account> | mac <service> <account> | delete <service> <account>")
}
