import { Controller } from "@hotwired/stimulus"

// Download-page wall for ad blockers: removes the Download buttons and shows
// the template. It walls only when the page's own ad loader failed (the layout
// sets window.adScriptState), so a whitelisted site or an unrelated cosmetic
// filter never walls a visitor who gets ads. A slow loader counts as "not
// blocked". The 3s wait ends before the 5s download countdown.
export default class extends Controller {
  static targets = ["template"]

  async connect() {
    if (await this.adScriptState() !== "blocked" || !this.element.isConnected) return

    document.querySelectorAll("[data-download-delay-target='button']")
      .forEach(el => (el.closest("form") || el).remove())
    this.element.append(this.templateTarget.content.cloneNode(true))
    document.body.classList.add("overflow-hidden")
  }

  reload() { window.location.reload() }

  adScriptState() {
    if (window.adScriptState) return Promise.resolve(window.adScriptState)
    return new Promise(resolve => {
      const done = () => resolve(window.adScriptState)
      document.addEventListener("ad-script", done, { once: true })
      setTimeout(done, 3000)
    })
  }
}
