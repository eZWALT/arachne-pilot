import { Controller } from "@hotwired/stimulus"

// Disable a Download button (and grey it out) for a few seconds after the
// user clicks it, so a second click doesn't fire another download. Re-enables
// after the cooldown so the user can grab another format if they want.
export default class extends Controller {
  static values = { cooldown: { type: Number, default: 5000 } }

  start() {
    // Let the page react to a download beginning (e.g. the credit-reward banner
    // unlocking). Bubbles to window as "download-button:started".
    this.dispatch("started")

    const btn = this.element.querySelector("button[type=submit]")
    if (!btn) return

    // Defer so the form submit has already begun.
    requestAnimationFrame(() => {
      btn.disabled = true
      btn.classList.add("opacity-60", "cursor-not-allowed")
    })

    setTimeout(() => {
      btn.disabled = false
      btn.classList.remove("opacity-60", "cursor-not-allowed")
    }, this.cooldownValue)
  }
}
