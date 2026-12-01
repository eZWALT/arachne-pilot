import { Controller } from "@hotwired/stimulus"

// Hides Download buttons for `delay` seconds while a countdown is shown
// next to each one. Reveals all buttons when the timer hits zero.
//
// Usage: data-controller="download-delay" data-download-delay-delay-value="5"
//   - one element with data-download-delay-target="countdown" per file
//   - one element with data-download-delay-target="button"   per file
export default class extends Controller {
  static targets = ["countdown", "button"]
  static values  = { delay: { type: Number, default: 5 } }

  connect() {
    this.remaining = this.delayValue
    this.render()
    this.timer = setInterval(() => {
      this.remaining -= 1
      this.render()
    }, 1000)
  }

  disconnect() {
    if (this.timer) clearInterval(this.timer)
  }

  render() {
    if (this.remaining > 0) {
      this.countdownTargets.forEach(el => {
        el.textContent = `Ready in ${this.remaining}s…`
      })
    } else {
      clearInterval(this.timer)
      this.countdownTargets.forEach(el => el.classList.add("hidden"))
      this.buttonTargets.forEach(el => el.classList.remove("hidden"))
    }
  }
}
