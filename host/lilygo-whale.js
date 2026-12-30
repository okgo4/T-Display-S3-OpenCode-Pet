// OpenCode server plugin. Never forward prompts, filenames, or session IDs.
import { createSocket } from "node:dgram"
import { randomUUID } from "node:crypto"

export const LilygoWhale = async ({ directory }) => {
  const source = randomUUID()
  const socket = createSocket("udp4")
  socket.on("error", () => {})
  socket.unref()
  const sessions = new Map()
  const timers = new Set()
  const priority = ["idle","result","thinking","working","done","failed","approval"]
  let last = "", changedAt = 0, closed = false, flush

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
    const delay = 5000 - (now - changedAt)
    if (last === "working" && state === "result" && delay > 0) {
      if (!flush) {
        flush = setTimeout(() => { flush = undefined; publish() }, delay)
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
      socket.send(JSON.stringify({ v: 1, source, state }), 43713, "127.0.0.1", () => {})
    }
  }
  const heartbeat = setInterval(() => publish(true), 1500)
  heartbeat.unref()
  publish()

  function active(id) {
    if (!sessions.has(id) || sessions.get(id).until) {
      sessions.set(id, {pending:new Set(), tools:new Set(), rejected:false, phase:"thinking"})
    }
    return sessions.get(id)
  }
  function finish(id, phase) {
    const s = active(id)
    s.pending.clear()
    s.tools.clear()
    s.phase = phase
    s.until = Date.now() + 5000
    const cleanup = setTimeout(() => {
      timers.delete(cleanup)
      if (!closed) publish()
    }, 5000)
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
        socket.close()
        return
      }
      const id = p.sessionID ?? p.part?.sessionID ?? p.info?.sessionID ?? p.info?.id
      if (!id) return
      const current = sessions.get(id)
      if (type === "permission.asked" || type === "permission.updated" || type === "question.asked") {
        active(id).pending.add(p.id)
      } else if (type === "permission.replied" || type === "question.replied" || type === "question.rejected") {
        if (!current) return
        current.pending.delete(p.requestID ?? p.permissionID)
        if (type === "question.rejected" || p.reply === "reject" || p.response === "reject") {
          current.rejected = true
        }
      } else if (type === "message.part.updated" && p.part?.type === "tool") {
        if (!current || current.until) return
        const key = p.part.callID ?? p.part.id
        if (["pending","running"].includes(p.part.state?.status)) current.tools.add(key)
        else current.tools.delete(key)
        current.phase = current.tools.size ? "working" : "result"
      } else if (type === "session.error") {
        if (p.error?.name === "MessageAbortedError" || current?.rejected) sessions.delete(id)
        else finish(id, "failed")
      } else if (type === "session.deleted") {
        sessions.delete(id)
      } else if (type === "session.idle" || (type === "session.status" && p.status?.type === "idle")) {
        if (!current || current.until) return
        if (current.rejected || current.pending.size) sessions.delete(id)
        else finish(id, "done")
      } else if (type === "session.status" && ["busy","retry"].includes(p.status?.type)) {
        active(id)
      } else return
      publish()
    }
  }
}
