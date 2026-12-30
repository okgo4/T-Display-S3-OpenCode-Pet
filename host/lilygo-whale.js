// OpenCode V1 plugin. Only aggregate state names ever leave the event handler.
import fs from "node:fs"
import { randomUUID } from "node:crypto"
import { execFile, execFileSync } from "node:child_process"
import { promisify } from "node:util"
import { join } from "node:path"
import { homedir } from "node:os"
import { createRequire } from "node:module"

const priority = ["idle", "result", "thinking", "working", "done", "failed", "approval"]
const platform = process.platform === "win32" ? "WIN" : "LINUX"
const heartbeatMs = 1500
const peerTtlMs = 5000
const terminalMs = 5000
const minWorkMs = 5000
const retryMs = platform === "WIN" ? 8000 : 2000
const debug = (...args) => {
  if (process.env.LILYGO_DEBUG === "1") console.error("[lilygo]", ...args)
}

function linuxPort() {
  const candidates = fs.readdirSync("/sys/class/tty").filter((name) => {
    if (!/^ttyACM\d+$/.test(name)) return false
    try {
      const attr = (key) =>
        fs.readFileSync("/sys/class/tty/" + name + "/device/../" + key, "utf8").trim()
      return (
        attr("idVendor") === "303a" &&
        attr("idProduct") === "1001" &&
        (!process.env.LILYGO_SERIAL || attr("serial") === process.env.LILYGO_SERIAL) &&
        (!process.env.LILYGO_PORT || "/dev/" + name === process.env.LILYGO_PORT)
      )
    } catch {
      return false
    }
  })
  if (candidates.length !== 1) throw Error("Expected one matching ESP32-S3 USB device")
  const path = "/dev/" + candidates[0]
  const { O_RDWR, O_NONBLOCK, O_NOCTTY } = fs.constants
  const fd = fs.openSync(path, O_RDWR | O_NONBLOCK | O_NOCTTY)
  try {
    execFileSync(
      "/usr/bin/stty",
      ["-F", path, "115200", "raw", "-echo", "clocal", "-hupcl", "min", "0", "time", "0"],
      { timeout: 1000, stdio: "ignore" },
    )
    const bytes = Buffer.alloc(512)
    return {
      read() {
        try {
          return bytes.toString("ascii", 0, fs.readSync(fd, bytes, 0, bytes.length, null))
        } catch (e) {
          if (e.code === "EAGAIN") return ""
          throw e
        }
      },
      write(line) {
        if (fs.writeSync(fd, Buffer.from(line)) !== line.length) throw Error("Short serial write")
      },
      close() {
        fs.closeSync(fd)
      },
    }
  } catch (e) {
    fs.closeSync(fd)
    throw e
  }
}

// Windows x64 uses Win32 directly. No libuv serial addon or background shell.
let kernel
async function windowsApi() {
  if (kernel) return kernel
  const signatures = {
    CreateFileW: ["i64", "ptr", "u32", "u32", "ptr", "u32", "u32", "ptr"],
    GetCommState: ["i32", "i64", "ptr"],
    SetCommState: ["i32", "i64", "ptr"],
    SetCommTimeouts: ["i32", "i64", "ptr"],
    CloseHandle: ["i32", "i64"],
    ReadFile: ["i32", "i64", "ptr", "u32", "ptr", "ptr"],
    WriteFile: ["i32", "i64", "ptr", "u32", "ptr", "ptr"],
  }
  if (globalThis.Bun) {
    const { dlopen } = await import("bun:ffi")
    const spec = Object.fromEntries(
      Object.entries(signatures).map(([name, [returns, ...args]]) => [name, { returns, args }]),
    )
    kernel = dlopen("kernel32.dll", spec).symbols
  } else {
    const lib = createRequire(import.meta.url)("koffi").load("kernel32.dll")
    const types = { ptr: "void *", i32: "int32_t", i64: "int64_t", u32: "uint32_t" }
    kernel = Object.fromEntries(
      Object.entries(signatures).map(([name, [ret, ...args]]) => [
        name,
        lib.func(
          name,
          types[ret],
          args.map((a) => types[a]),
        ),
      ]),
    )
  }
  return kernel
}

async function windowsPort() {
  let path = process.env.LILYGO_PORT
  if (!path) {
    const { stdout } = await promisify(execFile)(
      "powershell.exe",
      [
        "-NoProfile",
        "-NonInteractive",
        "-Command",
        "Get-CimInstance Win32_SerialPort | Where-Object PNPDeviceID -like '*VID_303A&PID_1001*' | Select-Object -ExpandProperty DeviceID",
      ],
      { windowsHide: true, timeout: 5000 },
    )
    path = stdout.trim()
  }
  if (!/^COM[1-9]\d*$/i.test(path)) throw Error("Expected one ESP32-S3 COM port")
  const api = await windowsApi()
  const handle = api.CreateFileW(
    Buffer.from("\\\\.\\" + path + "\0", "utf16le"),
    0xc0000000,
    0,
    null,
    3,
    0,
    null,
  )
  if (Number(handle) === -1) throw Error("COM port unavailable")
  try {
    const dcb = Buffer.alloc(28)
    dcb.writeUInt32LE(28)
    if (!api.GetCommState(handle, dcb)) throw Error("GetCommState failed")
    dcb.writeUInt32LE(115200, 4)
    dcb.writeUInt32LE(1, 8) // fBinary, no flow control, DTR and RTS off
    dcb[18] = 8
    dcb[19] = 0
    dcb[20] = 0
    const timeouts = new Uint32Array([0xffffffff, 0, 0, 0, 50])
    if (!api.SetCommState(handle, dcb) || !api.SetCommTimeouts(handle, timeouts))
      throw Error("COM setup failed")
    const bytes = Buffer.alloc(512),
      count = new Uint32Array(1)
    return {
      read() {
        if (!api.ReadFile(handle, bytes, bytes.length, count, null)) throw Error("COM read failed")
        return bytes.toString("ascii", 0, count[0])
      },
      write(line) {
        if (
          !api.WriteFile(handle, Buffer.from(line), line.length, count, null) ||
          count[0] !== line.length
        )
          throw Error("COM write failed")
      },
      close() {
        api.CloseHandle(handle)
      },
    }
  } catch (e) {
    api.CloseHandle(handle)
    throw e
  }
}

function readPeers(dir, id, now) {
  const peers = fs
    .readdirSync(dir)
    .filter((name) => /^\d{13}-[0-9a-f-]{36}$/.test(name))
    .sort()
  let first,
    rank = 0
  for (const name of peers) {
    try {
      const path = join(dir, name)
      const info = fs.lstatSync(path)
      if (!info.isFile() || info.size > 16) continue
      if (now - info.mtimeMs > peerTtlMs) {
        if (now - info.mtimeMs > 60000 && name !== id) fs.unlinkSync(path)
        continue
      }
      const n = priority.indexOf(fs.readFileSync(path, "utf8"))
      if (n < 0) continue
      first ??= name
      rank = Math.max(rank, n)
    } catch {} // The instance may have closed after readdir.
  }
  return { owner: first === id, state: priority[rank] }
}

// Each plugin instance has a private, expiring status file. Only the oldest
// live instance opens USB. This also works across independent OpenCode processes.
function display({ openPort = platform === "WIN" ? windowsPort : linuxPort, runtimeDir } = {}) {
  const base = process.env.XDG_RUNTIME_DIR || process.env.LOCALAPPDATA || join(homedir(), ".cache")
  const dir = runtimeDir ?? join(base, "lilygo-opencode")
  const id = Date.now() + "-" + randomUUID()
  const file = join(dir, id)
  let port,
    opening = false,
    closed = false,
    retry = 0,
    until = 0,
    sent = 0,
    ready = false,
    latest = "",
    pending = "",
    buffer = ""
  let current = "idle",
    nextCheck = 0,
    owner = false
  function disconnect() {
    try {
      port?.close()
    } catch {}
    port = undefined
    ready = false
    latest = pending = buffer = ""
  }
  function failure(e) {
    disconnect()
    retry = Date.now() + retryMs
    debug(e.message)
  }
  async function open() {
    opening = true
    try {
      const connection = await openPort()
      if (closed || !owner) {
        connection.close()
        return
      }
      port = connection
      until = Date.now() + 3000
    } catch (e) {
      failure(e)
    } finally {
      opening = false
    }
  }
  function readReplies() {
    buffer += port.read()
    let newline
    while ((newline = buffer.indexOf("\n")) >= 0) {
      const line = buffer.slice(0, newline).trim()
      buffer = buffer.slice(newline + 1)
      if (line === "WHALE/1 READY") ready = true
      if (line.startsWith("PLAY ")) {
        if (!/^PLAY \d+ \d+ \d+ \d+ 3 0 \d+$/.test(line))
          throw Error("Expected a local playback firmware v3")
        debug(line)
      }
      if (pending && line === "ACK " + pending) {
        debug(line)
        pending = ""
      }
    }
    if (buffer.length > 256) buffer = ""
  }
  function tick() {
    if (closed) return
    try {
      const now = Date.now()
      if (now >= nextCheck) {
        nextCheck = now + 300
        const peers = readPeers(dir, id, now)
        current = peers.state
        owner = peers.owner
        if (!owner && port) disconnect()
      }
      if (!owner) return
      if (!port) {
        if (!opening && now >= retry) void open()
        return
      }
      readReplies()
      if ((!ready || pending) && now >= until) throw Error("USB handshake or ACK timeout")
      if (ready && !pending && (current !== latest || now - sent >= heartbeatMs)) {
        pending = "WHALE/1 " + current + " " + platform
        port.write(pending + "\n")
        latest = current
        sent = now
        until = now + 1100
      }
    } catch (e) {
      failure(e)
    }
  }
  let previous
  const poll = setInterval(tick, 100)
  poll.unref()
  return {
    publish(state) {
      try {
        if (state === previous && fs.existsSync(file)) {
          const now = new Date()
          fs.utimesSync(file, now, now)
        } else {
          fs.mkdirSync(dir, { recursive: true, mode: 0o700 })
          // Prevent other instances from seeing half-written updates.
          const tmp = file + ".tmp"
          fs.writeFileSync(tmp, state, { mode: 0o600 })
          fs.renameSync(tmp, file)
          previous = state
        }
        nextCheck = 0
        tick()
      } catch (e) {
        failure(e)
      }
    },
    close() {
      closed = true
      clearInterval(poll)
      try {
        fs.unlinkSync(file)
      } catch {}
      disconnect()
    },
  }
}

export const LilygoWhale = async ({ directory, whaleOutput, whaleDevice }) => {
  const output = whaleOutput ?? display(whaleDevice)
  const sessions = new Map()
  const timers = new Set()
  let last = "",
    changedAt = 0,
    closed = false,
    flush

  function publish(force = false) {
    if (closed) return
    const now = Date.now()
    let state = "idle"
    for (const [id, session] of sessions) {
      if (session.until && now >= session.until) {
        sessions.delete(id)
        continue
      }
      const next = session.pending.size ? "approval" : session.phase
      if (priority.indexOf(next) > priority.indexOf(state)) state = next
    }
    // As in dsh-pet, debounce only working -> result. Never delay approval.
    const delay = minWorkMs - (now - changedAt)
    if (last === "working" && state === "result" && delay > 0) {
      if (!flush) {
        flush = setTimeout(() => {
          flush = undefined
          publish()
        }, delay)
        flush.unref()
      }
      state = last
    } else if (flush) {
      clearTimeout(flush)
      flush = undefined
    }
    if (force || state !== last) {
      if (state !== last) changedAt = now
      last = state
      output.publish(state)
    }
  }
  const heartbeat = setInterval(() => publish(true), heartbeatMs)
  heartbeat.unref()
  publish()

  function active(id) {
    if (!sessions.has(id) || sessions.get(id).until) {
      sessions.set(id, { pending: new Set(), tools: new Set(), rejected: false, phase: "thinking" })
    }
    return sessions.get(id)
  }
  function finish(id, phase) {
    const s = active(id)
    s.pending.clear()
    s.tools.clear()
    s.phase = phase
    s.until = Date.now() + terminalMs
    const cleanup = setTimeout(() => {
      timers.delete(cleanup)
      if (!closed) publish()
    }, terminalMs)
    cleanup.unref()
    timers.add(cleanup)
  }

  return {
    event: async ({ event }) => {
      if (closed) return
      const { type, properties: p = {} } = event
      if (type === "server.instance.disposed" && (!p.directory || directory === p.directory)) {
        clearInterval(heartbeat)
        for (const timer of timers) clearTimeout(timer)
        timers.clear()
        clearTimeout(flush)
        closed = true
        output.close()
        return
      }
      const id = p.sessionID ?? p.part?.sessionID ?? p.info?.sessionID ?? p.info?.id
      if (!id) return
      const current = sessions.get(id)
      if (
        type === "permission.asked" ||
        type === "permission.updated" ||
        type === "question.asked"
      ) {
        active(id).pending.add(p.id)
      } else if (
        type === "permission.replied" ||
        type === "question.replied" ||
        type === "question.rejected"
      ) {
        if (!current) return
        current.pending.delete(p.requestID ?? p.permissionID)
        if (type === "question.rejected" || p.reply === "reject" || p.response === "reject") {
          current.rejected = true
        }
      } else if (type === "message.part.updated" && p.part?.type === "tool") {
        if (!current || current.until) return
        const key = p.part.callID ?? p.part.id
        if (["pending", "running"].includes(p.part.state?.status)) current.tools.add(key)
        else current.tools.delete(key)
        current.phase = current.tools.size ? "working" : "result"
      } else if (type === "session.error") {
        if (p.error?.name === "MessageAbortedError" || current?.rejected) sessions.delete(id)
        else finish(id, "failed")
      } else if (type === "session.deleted") {
        sessions.delete(id)
      } else if (
        type === "session.idle" ||
        (type === "session.status" && p.status?.type === "idle")
      ) {
        if (!current || current.until) return
        if (current.rejected || current.pending.size) sessions.delete(id)
        else finish(id, "done")
      } else if (type === "session.status" && ["busy", "retry"].includes(p.status?.type)) {
        active(id)
      } else return
      publish()
    },
  }
}
