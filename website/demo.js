// Loads the whole recording before someone reaches it, so it plays without a pause. The page itself doesn't wait for it.
const video = document.querySelector('video')
const near = new IntersectionObserver(([entry]) => {
  if (!entry.isIntersecting) return
  near.disconnect()
  video.preload = 'auto'
}, { rootMargin: '600px' })
addEventListener('load', () => near.observe(video))
