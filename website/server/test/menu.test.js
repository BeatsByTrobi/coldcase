// The menu in a real browser: whole on a computer, compact on a phone. Needs Chrome; without it this is skipped.
import assert from 'node:assert/strict'
import { existsSync } from 'node:fs'
import { createServer } from 'node:http'
import { test } from 'node:test'
import { chromium } from 'playwright-core'
import { ADMIN, freePort, NORMAL, registered, start } from './helpers.js'

const executablePath = [process.env.CHROME, '/usr/bin/google-chrome', '/opt/pw-browsers/chromium', '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
  'C:/Program Files/Google/Chrome/Application/chrome.exe'].find((path) => path && existsSync(path))
const skip = !executablePath && !process.env.CI && 'Chrome is not installed'
const PAGES = ['/', '/cloud.html', '/wiki.html', '/terms.html', '/privacy.html', '/cookies.html', '/contact.html', '/nothing-here']
const ABOUT = ['Cloud', 'How it works', 'Wiki', 'GitHub', 'Install']

const open = async (t) => {
  const browser = await chromium.launch({ executablePath, args: ['--no-sandbox'] })
  t.after(() => browser.close())
  return browser
}
const look = (page) => page.evaluate(() => {
  const seen = [...document.querySelectorAll('header nav a, header nav button')].filter((item) => item.checkVisibility())
  const boxes = [document.querySelector('.brand'), ...seen].map((item) => item.getBoundingClientRect())
  return { names: seen.map((item) => item.textContent.trim()), height: Math.max(...boxes.map((box) => box.height)),
    fits: document.documentElement.scrollWidth <= innerWidth && boxes.every((box, n) => box.right <= innerWidth && (!n || box.left >= boxes[n - 1].right)) }
})

test('computers get the whole menu and phones the compact one, on every page', { skip }, async (t) => {
  const site = await start(t)
  const browser = await open(t)
  const closed = await start(t, { env: { RESEND_API_KEY: '' } })
  const people = [[undefined, ['Log in', 'Sign up'], ['/login', '/register']], [undefined, [], ['/register'], closed], [await registered(site, NORMAL), ['Account'], ['/account']],
    [await registered(site, ADMIN), ['Admin', 'Account'], ['/account', '/admin']]]
  await Promise.all(people.map(async ([who, own, more, { base } = site]) => {
    const context = await browser.newContext()
    if (who) await context.addCookies([{ name: 'session', value: who.cookies.get('session'), url: site.base }])
    const page = await context.newPage()
    for (const path of [...PAGES, ...more]) {
      await page.goto(base + path)
      for (const width of [841, 1024, 1280, 1440, 1920]) {
        await page.setViewportSize({ width, height: 800 })
        const { names, height, fits } = await look(page)
        assert.deepEqual(names, [...ABOUT, ...own], `${path} at ${width}`)
        assert.ok(fits && height <= 40, `${path} at ${width}: one row, ${height} high`)
      }
      for (const width of [320, 360, 390, 768, 840]) {
        await page.setViewportSize({ width, height: 800 })
        const { names, fits } = await look(page)
        assert.deepEqual(names, ['Cloud', 'Menu'], `${path} at ${width}`)
        assert.ok(fits, `${path} at ${width}`)
      }
    }
    // By keyboard on a phone: open it, go in, and close it with Escape.
    await page.setViewportSize({ width: 390, height: 800 })
    await page.goto(base)
    await page.focus('header .near')
    await page.keyboard.press('Enter')
    await page.keyboard.press('Tab')
    assert.equal(await page.evaluate(() => document.activeElement.closest('#menu') && document.activeElement.textContent), 'Cloud')
    await page.keyboard.press('Escape')
    assert.deepEqual((await look(page)).names, ['Cloud', 'Menu'])
  }))
})

test('a browser that still has the stylesheet from before a deploy gets the new one', { skip }, async (t) => {
  const port = await freePort()
  // The website of before: the same address, an old stylesheet, and permission to keep it for an hour.
  const before = createServer((req, res) => (req.url === '/style.css'
    ? res.writeHead(200, { 'content-type': 'text/css', 'cache-control': 'public, max-age=3600' }).end('body{color:red}')
    : res.writeHead(200, { 'content-type': 'text/html' }).end('<link rel="stylesheet" href="/style.css">Old')))
  await new Promise((done) => before.listen(port, done))
  const page = await (await open(t)).newPage({ viewport: { width: 1280, height: 800 } })
  await page.goto(`http://localhost:${port}/`)
  before.closeAllConnections()
  await new Promise((done) => before.close(done))
  const site = await start(t, { env: { PORT: String(port) } })
  await page.goto(`${site.base}/cloud.html`)
  assert.deepEqual((await look(page)).names, [...ABOUT, 'Log in', 'Sign up'])
})
