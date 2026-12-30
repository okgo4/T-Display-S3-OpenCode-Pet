import test from "node:test"
import assert from "node:assert/strict"
import dgram from "node:dgram"
import { syncBuiltinESMExports } from "node:module"
import { LilygoWhale } from "../host/lilygo-whale.js"

test("multiple sessions, questions, errors and permission replies", async (t) => {
  let now = 10000
  t.mock.method(Date, "now", () => now)
  const states = []
  t.mock.method(dgram, "createSocket", () => ({
    on() {},
    unref() {},
    close() {},
    send(packet, port, address) {
      assert.equal(address, "127.0.0.1")
      assert.equal(port, 43713)
      const data = JSON.parse(packet)
      assert.deepEqual(Object.keys(data), ["v", "source", "state"])
      states.push(data.state)
    },
  }))
  syncBuiltinESMExports()
  const plugin = await LilygoWhale({ directory: "test" })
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
