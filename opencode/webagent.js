// OpenCode v2 local server plugin. Only an explicit slash command opens a window.
// No model call, shell interpolation, or access to clipboard or session history.
import { spawn } from "node:child_process"
import { homedir } from "node:os"
import { join } from "node:path"

function launch(program, text) {
  return new Promise((resolve, reject) => {
    const child = spawn(join(homedir(), ".local", "bin", program), [], {
      detached: true,
      cwd: homedir(),
      env: { ...process.env, WEBAGENT_INITIAL_PROMPT: text || "" },
      stdio: "ignore",
    })
    child.once("error", reject)
    child.once("spawn", () => {
      child.unref()
      resolve()
    })
  })
}

export default {
  id: "webagent",
  async setup(ctx) {
    await ctx.command.transform((editor) => {
      editor.add({
        name: "webagent",
        description: "Open WebAgent to combine your prompt with extracted document text",
        execute: async ({ prompt }) => launch("webagent", prompt.text),
      })
      editor.add({
        name: "study-relay",
        description: "Open the manual study relay with DocParse tools",
        execute: async ({ prompt }) => launch("webagent-relay", prompt.text),
      })
    })
  },
}
