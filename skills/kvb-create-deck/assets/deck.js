const root = document.documentElement
const find = selector => document.querySelector(selector)
const all = selector => [...document.querySelectorAll(selector)]
const slides = all('.slide')
const STEPS = { ArrowRight: 1, PageDown: 1, ' ': 1, ArrowLeft: -1, PageUp: -1 }
const WIDE = 900
const LANGUAGES = ['de', 'en']
let now = 0

function show (number) {
  now = Math.max(0, Math.min(slides.length - 1, number))
  slides.forEach((slide, index) => slide.classList.toggle('on', index === now))
  find('.count b').textContent = now + 1
  find('.progress span').style.width = `${100 * (now + 1) / slides.length}%`
  find('.back').disabled = now === 0
  find('.next').disabled = now === slides.length - 1
  scrollTo(0, 0)
}

function turn (number) {
  show(number)
  history.replaceState(null, '', `#${slides[now].id}`)
}

function fit () {
  slides.forEach(slide => {
    slide.style.removeProperty('--fit')
    if (innerWidth < WIDE) return
    const open = slide.classList.contains('on')
    const stage = slide.querySelector('.stage')
    slide.classList.add('on')
    for (let scale = 1; scale > 0.6 && stage.offsetHeight > stage.offsetWidth * 9 / 16 + 1; scale -= 0.03) slide.style.setProperty('--fit', scale)
    slide.classList.toggle('on', open)
  })
}

function speak (language) {
  root.lang = language
  document.title = root.getAttribute(`data-title-${language}`)
  fit()
}

function fromHash () {
  const number = slides.findIndex(slide => `#${slide.id}` === location.hash)
  show(number === -1 ? 0 : number)
  find('#index').hidePopover()
}

function explain (quiz, right) {
  quiz.querySelector('.why').replaceChildren(quiz.querySelector(right ? '.yes' : '.no').content.cloneNode(true))
}

function pick (button) {
  const slide = button.closest('.slide')
  const right = button.classList.contains('right')
  slide.querySelectorAll(`[data-answer="${button.dataset.answer}"]`).forEach(same => same.classList.add('picked'))
  slide.querySelectorAll('.quiz').forEach(quiz => explain(quiz, right))
  fit()
}

function elsewhere (event) {
  if (event.altKey || event.ctrlKey || event.metaKey || find(':popover-open')) return true
  if (event.key === ' ') return event.target.closest('button, a')
  return event.key.startsWith('Arrow') && event.target.closest('.scroll, pre')
}

root.classList.add('js')
find('.back').onclick = () => turn(now - 1)
find('.next').onclick = () => turn(now + 1)
find('.language').onclick = () => speak(LANGUAGES.find(language => language !== root.lang))
all('.answer').forEach(button => { button.onclick = () => pick(button) })
addEventListener('hashchange', fromHash)
addEventListener('beforeprint', () => all('.quiz').forEach(quiz => explain(quiz, true)))
addEventListener('keydown', event => {
  if (elsewhere(event)) return
  if (STEPS[event.key]) { event.preventDefault(); turn(now + STEPS[event.key]) }
  if (event.key === 'Home') turn(0)
  if (event.key === 'End') turn(slides.length - 1)
})
let startX, startY
addEventListener('touchstart', event => { ({ clientX: startX, clientY: startY } = event.touches[0]) }, { passive: true })
addEventListener('touchend', event => {
  const { clientX, clientY } = event.changedTouches[0]
  if (event.target.closest('pre, .scroll')) return
  if (Math.abs(clientX - startX) > 70 && Math.abs(clientY - startY) < 50) turn(now + (clientX < startX ? 1 : -1))
}, { passive: true })
addEventListener('resize', fit)
fromHash()
speak(navigator.language.startsWith('de') ? 'de' : 'en')
