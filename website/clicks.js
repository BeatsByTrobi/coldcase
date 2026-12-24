// Counts clicks on links to other sites. It sends the link and nothing about you.
if (navigator.doNotTrack !== '1' && !navigator.globalPrivacyControl && !location.hostname.endsWith('github.io')) {
  addEventListener('click', (event) => {
    const link = event.target.closest?.('a[href^="http"]')
    if (link && link.origin !== location.origin) navigator.sendBeacon('/api/click', link.href)
  })
}
