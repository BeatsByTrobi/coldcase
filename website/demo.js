// Loads the whole recording before someone reaches it, so it plays without a pause. The page itself doesn't wait for it.
const video = document.querySelector('video')
const near = new IntersectionObserver(([entry]) => {
  if (!entry.isIntersecting) return
  near.disconnect()
  video.preload = 'auto'
}, { rootMargin: '600px' })
addEventListener('load', () => near.observe(video))

// Some links in the menu go to a place on this same page, so the menu has to get out of the way.
const menu = document.getElementById('menu')
menu.addEventListener('click', (event) => { if (event.target.closest('a')) menu.hidePopover?.() })
