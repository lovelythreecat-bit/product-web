import { randomUUID } from 'node:crypto'
import { runtimePointer } from './runtime-directory'
import { spawn } from 'node:child_process'
import { readFile, mkdir, writeFile } from 'node:fs/promises'
import { resolve } from 'node:path'
import { createServer } from 'vite'
import { stopOwnedRuntime, waitForHealth } from './runtime-lifecycle'
import type { FullConfig } from '@playwright/test'

export default async function setup(_config: FullConfig) {
  const root = resolve('.cache/browser/TEST_ONLY-' + randomUUID())
  await mkdir(root, { recursive: true })
  const child = spawn(resolve('../backend/.venv/Scripts/python.exe'), ['-X','utf8','-B','-m','tests.browser_support.runtime','--root',root], {cwd:resolve('../backend'),windowsHide:true,stdio:'ignore'})
  let spawnError:Error|undefined
  child.on('error', error => { spawnError = error })
  let vite: Awaited<ReturnType<typeof createServer>> | undefined
  let control: {url:string;token:string} | undefined
  let shutdownPromise:Promise<void>|undefined
  const shutdown = () => shutdownPromise ??= (async () => {
    let cleanupError:unknown
    try {await stopOwnedRuntime({child,control,vite})}
    catch(error) {cleanupError=error}
    finally {
      const exitObserved=child.exitCode !== null || child.signalCode !== null
      await writeFile(resolve(root,'processes.json'),JSON.stringify({pid:child.pid,exitCode:child.exitCode,signal:child.signalCode,exitObserved,cleanupError:cleanupError instanceof Error ? cleanupError.message : null,closedAt:new Date().toISOString()},null,2))
    }
    if (cleanupError) throw cleanupError
  })()
  try {
    const deadline = Date.now()+45000
    while (true) {
      if (spawnError || child.exitCode !== null || child.signalCode !== null) throw new Error('TEST_ONLY runtime startup failed. Check backend/.env.test and isolated services.')
      try {control = JSON.parse(await readFile(resolve(root,'control.json'),'utf8')); break} catch {}
      if (Date.now()>deadline) throw new Error('TEST_ONLY runtime readiness timeout.')
      await new Promise(r=>setTimeout(r,100))
    }
    vite = await createServer({
      configFile: resolve('vite.config.ts'),
      server: {
        https: { cert: await readFile(resolve(root, 'cert.pem')), key: await readFile(resolve(root, 'key.pem')) },
        proxy: { '/api': { target: 'http://127.0.0.1:18018', changeOrigin: false, xfwd: true } },
      },
    })
    await vite.listen()
    await waitForHealth('https://127.0.0.1:15173/api/v1/health/ready',deadline)
    await writeFile(resolve(root,'startup.json'),JSON.stringify({pid:child.pid,healthyAt:new Date().toISOString(),origin:'https://127.0.0.1:15173'},null,2))
    // Publish only after this run has acquired both exclusive loopback ports.
    await writeFile(runtimePointer, root)
    return shutdown
  } catch(error) {
    try {await shutdown()} catch(cleanupError) {throw new AggregateError([error,cleanupError],'Runtime startup and cleanup failed')}
    throw error
  }
}
