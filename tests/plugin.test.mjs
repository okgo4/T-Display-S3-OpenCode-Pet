import test from "node:test"
import assert from "node:assert/strict"
import fs from "node:fs"
import { tmpdir } from "node:os"
import { join } from "node:path"
import { LilygoWhale } from "../host/lilygo-whale.js"

test("multiple sessions, questions, errors and permission replies", async (t) => {
  let now = 10000
  t.mock.method(Date, "now", () => now)
  const states = []
  const plugin = await LilygoWhale({
    directory: "test",
    whaleOutput: {
      publish(state) {
        states.push(state)
      },
      close() {},
    },
  })
  const send = (type, sessionID, props = {}) =>
    plugin.event({ event: { type, properties: { sessionID, ...props } } })
  const busy = (id) => send("session.status", id, { status: { type: "busy" } })
  await busy("a")
  const tool = (status) =>
    send("message.part.updated", "a", { part: { type: "tool", callID: "t", state: { status } } })
  await tool("running")
  await tool("completed")
  assert.equal(states.at(-1), "working")
  now += 5100
  await tool("completed")
  assert.equal(states.at(-1), "result")
  await busy("b")
  await send("permission.asked", "a", { id: "p" })
  await send("question.asked", "b", { id: "q" })
  await send("permission.replied", "a", { requestID: "p", reply: "once" })
  await send("session.idle", "a")
  assert.equal(states.at(-1), "approval")
  await send("question.replied", "b", { requestID: "q" })
  await send("session.status", "b", { status: { type: "idle" } })
  await send("session.idle", "b")
  assert.deepEqual(states, [
    "idle",
    "thinking",
    "working",
    "result",
    "thinking",
    "approval",
    "done",
  ])
  now += 5100
  await busy("c")
  await send("session.error", "c")
  await send("session.idle", "c")
  assert.equal(states.at(-1), "failed")
  now += 5100
  await busy("d")
  await send("permission.updated", "d", { id: "p" })
  await send("permission.replied", "d", { permissionID: "p", response: "reject" })
  await send("session.idle", "d")
  assert.equal(states.at(-1), "idle")
  await send("server.instance.disposed", null, { directory: "test" })
})

test("direct USB waits for READY, arbitrates ownership, and reconnects after loss", async (t) => {
  // Advance the USB retry clock explicitly. Windows retries after eight seconds.
  t.mock.timers.enable({ apis: ["Date", "setInterval"], now: Date.now() })
  const advance = async (ms) => {
    for (let left = ms; left > 0; left -= 100) {
      t.mock.timers.tick(Math.min(left, 100))
      await Promise.resolve()
    }
  }
  const runtimeDir = fs.mkdtempSync(join(tmpdir(), "whale-"))
  const writes = []
  let connected = 0,
    opens = 0,
    ready = false,
    lost = false
  const whaleDevice = {
    runtimeDir,
    openPort() {
      opens++
      connected++
      let rx = ""
      return {
        read() {
          if (lost) {
            lost = false
            throw Error("unplugged")
          }
          if (!ready) return ""
          const lines = rx
          rx = ""
          return "WHALE/1 READY\r\n" + lines
        },
        write(msg) {
          writes.push(msg)
          rx += "PLAY 0 2 27 0 3 0 0\nACK " + msg
        },
        close() {
          connected--
        },
      }
    },
  }
  const first = await LilygoWhale({ directory: "a", whaleDevice })
  await advance(30)
  const second = await LilygoWhale({ directory: "b", whaleDevice })
  const send = (instance, type, props = {}) =>
    instance.event({ event: { type, properties: { sessionID: "secret", ...props } } })
  const dispose = (instance) => send(instance, "server.instance.disposed")
  t.after(async () => {
    await dispose(first)
    await dispose(second)
    fs.rmSync(runtimeDir, { recursive: true, force: true })
  })
  await advance(150)
  assert.equal(writes.length, 0)
  assert.equal(connected, 1)
  ready = true
  await send(first, "session.status", { status: { type: "busy" } })
  await advance(250)
  await send(second, "permission.asked", { id: "req" })
  await advance(600)
  assert.equal(opens, 1)
  const platform = process.platform === "win32" ? "WIN" : "LINUX"
  assert.ok(writes.includes("WHALE/1 thinking " + platform + "\n"))
  assert.equal(writes.at(-1), "WHALE/1 approval " + platform + "\n")
  assert.deepEqual(
    fs
      .readdirSync(runtimeDir)
      .map((n) => fs.readFileSync(join(runtimeDir, n), "utf8"))
      .sort(),
    ["approval", "thinking"],
  )
  await dispose(first)
  await advance(700)
  assert.equal(opens, 2)
  assert.equal(connected, 1)
  lost = true
  await advance(8700)
  assert.equal(opens, 3)
  assert.equal(writes.at(-1), "WHALE/1 approval " + platform + "\n")
  // A steady state sends one heartbeat per interval, never screen data or clip IDs.
  const before = writes.length
  await advance(4500)
  assert.equal(writes.length - before, 3)
  for (const line of writes) {
    assert.ok(
      line === "WHALE/1 thinking " + platform + "\n" ||
        line === "WHALE/1 approval " + platform + "\n",
    )
  }
  await dispose(second)
  assert.equal(connected, 0)
  assert.deepEqual(fs.readdirSync(runtimeDir), [])
})
