import { Controller } from "@hotwired/stimulus"

// Toolbar lighting picker. HDRIs are Poly Haven CC0 at 1k, streamed on first
// use and cached per session; "soft" keeps the procedural RoomEnvironment.
// Real HDRIs (dark room, discrete light sources) give untextured/white models
// shaped highlights; under the flat bright RoomEnvironment they read as a
// shadeless silhouette (same fix as material_preview.js).
const ENVIRONMENTS = {
  studio:  { url: "/hdri/studio_small_09_1k.hdr", blur: 0.8, bg: 0.25 },
  sunset:  { url: "/hdri/venice_sunset_1k.hdr", blur: 0.6, bg: 0.55 },
  outdoor: { url: "/hdri/kloofendal_48d_partly_cloudy_puresky_1k.hdr", blur: 0.6, bg: 0.55 },
  soft:    {},
}

// Sketchfab-style 3D preview as the gallery's first slide. SEO-safe: the
// server-rendered poster <img> stays in the DOM as the LCP (Google indexes it
// and never waits on WebGL); after window load + idle we fetch Three.js + the
// GLB in the background and swap to the 3D slide — unless the visitor already
// picked an image thumb, in which case we leave them alone. The "3D" thumb
// re-enters the slide; image thumbs (gallery controller) leave it.
export default class extends Controller {
  static targets = ["stage", "canvas", "loading", "bar", "percent", "hint", "thumb3d", "rotateBtn", "embedPanel", "poster", "modeBtn", "animBtn", "envPanel", "envOption"]
  static values = { url: String, embed: Boolean, format: { type: String, default: "glb" } }

  connect() {
    this._alive = true
    this._userChose = false
    // Embed page (/embed/blend/:id): with a poster, WebGL boots only on the
    // play click (cheap for host pages); without one, load immediately.
    if (this.embedValue) {
      if (!this.hasPosterTarget) this._show3d()
      return
    }
    // Data-saver users keep the still image + tap-the-3D-thumb behavior.
    if (navigator.connection?.saveData) return
    const kick = () => (window.requestIdleCallback || ((f) => setTimeout(f, 200)))(() => this._autoload())
    // The 3D slide is the default, with the poster standing in until the GLB
    // arrives. Start fetching as soon as the poster itself has finished — the
    // GLB never contends with the LCP, but we don't wait for ads/thumbs either.
    const poster = document.getElementById("gallery-main")
    if (!poster || poster.complete) kick()
    else {
      poster.addEventListener("load", kick, { once: true })
      poster.addEventListener("error", kick, { once: true })
    }
  }

  disconnect() {
    this._alive = false
    this._stopLoop()
    this._ro?.disconnect()
    this._mixer?.stopAllAction()
    this.renderer?.dispose()
    this.scene?.traverse((o) => {
      o.geometry?.dispose()
      if (o.material) (Array.isArray(o.material) ? o.material : [o.material]).forEach((m) => m.dispose?.())
    })
    // Originals swapped out by clay/wireframe modes aren't in the scene graph.
    this._origMaterials?.forEach((m) => (Array.isArray(m) ? m : [m]).forEach((x) => x.dispose?.()))
    this._hdrCache?.forEach((t) => t.dispose())
    this._room?.dispose()
    this.renderer = null
    this.scene = null
    this._mixer = null
  }

  // 3D thumb click — show the slide immediately, progress overlay and all.
  enter() {
    this._userChose = true
    this._show3d()
  }

  // Image thumb click (gallery controller swaps the img) — just get
  // the 3D slide out of the way and remember the visitor chose a slide.
  exit() {
    this._userChose = true
    if (!this.hasStageTarget || this.stageTarget.classList.contains("hidden")) return
    if (document.fullscreenElement) document.exitFullscreen()
    this.stageTarget.classList.add("hidden")
    this._stopLoop()
  }

  toggleRotate() {
    if (!this.controls) return
    this.controls.autoRotate = !this.controls.autoRotate
    this._paintRotateBtn()
  }

  resetView() {
    if (!this.controls) return
    this.camera.position.copy(this._home)
    this.controls.target.set(0, 0, 0)
    this.controls.update()
  }

  fullscreen() {
    if (document.fullscreenElement) document.exitFullscreen()
    else this.stageTarget.requestFullscreen?.()
  }

  // Asset-page toolbar: show/hide the iframe-snippet panel.
  toggleEmbed() {
    if (this.hasEnvPanelTarget) this.envPanelTarget.classList.add("hidden")
    if (this.hasEmbedPanelTarget) this.embedPanelTarget.classList.toggle("hidden")
  }

  toggleEnvPanel() {
    if (this.hasEmbedPanelTarget) this.embedPanelTarget.classList.add("hidden")
    if (this.hasEnvPanelTarget) this.envPanelTarget.classList.toggle("hidden")
  }

  // Lighting option click. Remembered even before the viewer boots (the stage
  // is visible while the GLB streams), applied once the scene exists.
  setEnv(event) {
    this._pendingEnv = event.params.env
    if (this.hasEnvPanelTarget) this.envPanelTarget.classList.add("hidden")
    if (this.scene) this._applyEnv(this._pendingEnv)
  }

  // Embed poster's play button — dismiss the poster, boot the viewer.
  play() {
    if (this.hasPosterTarget) this.posterTarget.classList.add("hidden")
    this._show3d()
  }

  // Inspector: cycle textured → clay → wireframe.
  cycleMode() {
    if (!this.scene || !this._meshes) return
    const modes = ["textured", "clay", "wireframe"]
    this._applyMode(modes[(modes.indexOf(this._mode) + 1) % modes.length])
  }

  toggleAnim() {
    if (!this._mixer) return
    this._animPaused = !this._animPaused
    this._mixer.timeScale = this._animPaused ? 0 : 1
    this._paintAnimBtn()
  }

  // Background path: load everything while the poster is still showing, then
  // swap. On failure the poster simply stays — no error UI for a passive load.
  async _autoload() {
    if (!this._alive || this._userChose || this.scene) return
    if (this.hasHintTarget) this.hintTarget.classList.remove("hidden")
    try {
      await this._initOnce()
      if (this.hasHintTarget) this.hintTarget.classList.add("hidden")
      if (!this._alive || this._userChose) return
      this._show3d()
    } catch (e) {
      if (this.hasHintTarget) this.hintTarget.classList.add("hidden")
      // The 3D thumb was pre-selected server-side; hand the selection to the
      // first image (what's actually on screen) since 3D isn't coming.
      if (!this._userChose && this.hasThumb3dTarget) {
        this.thumb3dTarget.dataset.selected = "false"
        const first = this.element.querySelector("#gallery-thumbs button[data-full-src]")
        if (first) first.dataset.selected = "true"
      }
      console.error("[blend-viewer] background load failed", e)
    }
  }

  async _show3d() {
    this._selectThumb3d()
    if (this.hasHintTarget) this.hintTarget.classList.add("hidden")
    this._showStage()
    if (this.scene) {
      this.loadingTarget.classList.add("hidden")
      this._startLoop()
      return
    }
    try {
      await this._initOnce()
      if (!this._alive) return
      this.loadingTarget.classList.add("hidden")
      this._startLoop()
    } catch (e) {
      console.error("[blend-viewer] load failed", e)
      const blendErr = e?.message?.startsWith("BLEND_")
      if (this._alive) this.loadingTarget.innerHTML =
        `<p class="text-sm text-white/70 max-w-xs text-center">${blendErr
          ? "This .blend can't be previewed in the browser. Download it to open in Blender."
          : "Could not load the 3D preview."}</p>`
    }
  }

  _initOnce() {
    this._initPromise ||= this._init()
    return this._initPromise
  }

  _showStage() {
    const el = this.stageTarget
    if (!el.classList.contains("hidden")) return
    el.classList.remove("hidden")
    el.classList.add("opacity-0")
    requestAnimationFrame(() => {
      this._resize()
      el.classList.remove("opacity-0")
    })
  }

  // Mirror the gallery's data-selected handling for the 3D thumb.
  _selectThumb3d() {
    if (!this.hasThumb3dTarget) return
    this.element.querySelectorAll("#gallery-thumbs button").forEach((b) => (b.dataset.selected = "false"))
    this.thumb3dTarget.dataset.selected = "true"
  }

  async _init() {
    const [THREE, { OrbitControls }, { RoomEnvironment }, { GLTFLoader }, { RGBELoader }] = await Promise.all([
      import("three"),
      import("three/addons/controls/OrbitControls.js"),
      import("three/addons/environments/RoomEnvironment.js"),
      import("three/addons/loaders/GLTFLoader.js"),
      import("three/addons/loaders/RGBELoader.js"),
    ])
    if (!this._alive) return
    this._T = { THREE, RoomEnvironment, RGBELoader }

    const canvas = this.canvasTarget
    const w = canvas.clientWidth || 640
    const h = canvas.clientHeight || 480

    this.renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true })
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2))
    this.renderer.setSize(w, h, false)
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping
    this.renderer.shadowMap.enabled = true
    this.renderer.shadowMap.type = THREE.PCFSoftShadowMap

    this.scene = new THREE.Scene()
    this.camera = new THREE.PerspectiveCamera(38, w / h, 0.01, 100)
    this._home = new THREE.Vector3(1.7, 0.9, 2.5)
    this.camera.position.copy(this._home)

    // Procedural room immediately so the first paint is lit, then the chosen
    // HDRI streams in and swaps (on load failure the room simply stays).
    this.scene.environment = this._roomEnv()
    this._applyEnv(this._pendingEnv || "studio")
    const key = new THREE.DirectionalLight(0xffffff, 0.9)
    key.position.set(2, 3, 2)
    key.castShadow = true
    key.shadow.mapSize.set(1024, 1024)
    key.shadow.camera.left = key.shadow.camera.bottom = -3
    key.shadow.camera.right = key.shadow.camera.top = 3
    key.shadow.camera.near = 0.1
    key.shadow.camera.far = 10
    key.shadow.bias = -0.0005
    key.shadow.radius = 6
    this.scene.add(key, new THREE.AmbientLight(0xffffff, 0.2))

    this.controls = new OrbitControls(this.camera, canvas)
    this.controls.enableDamping = true
    this.controls.enablePan = false
    this.controls.minDistance = 0.8
    this.controls.maxDistance = 8
    this.controls.autoRotate = !window.matchMedia("(prefers-reduced-motion: reduce)").matches
    this.controls.autoRotateSpeed = 1.2
    // First grab = the visitor took the wheel; stop spinning for good.
    this.controls.addEventListener("start", () => {
      if (!this.controls.autoRotate) return
      this.controls.autoRotate = false
      this._paintRotateBtn()
    })

    const { root, animations } = this.formatValue === "blend"
      ? await this._loadBlend()
      : await this._loadGltf(GLTFLoader)
    if (!this._alive) return

    // Normalize: center at origin, longest axis spans 2 units, so the fixed
    // camera frames any model regardless of its native scale.
    const group = new THREE.Group()
    group.add(root)
    const box = new THREE.Box3().setFromObject(root)
    const center = box.getCenter(new THREE.Vector3())
    const size = box.getSize(new THREE.Vector3())
    const scale = 2 / (Math.max(size.x, size.y, size.z) || 1)
    group.scale.setScalar(scale)
    group.position.copy(center).multiplyScalar(-scale)
    this.scene.add(group)

    // Inspector bookkeeping: remember each mesh's material so clay/wireframe
    // modes can swap in a shared neutral material and back.
    this._meshes = []
    this._origMaterials = new Map()
    group.traverse((o) => {
      if (!o.isMesh) return
      o.castShadow = true
      this._meshes.push(o)
      this._origMaterials.set(o, o.material)
    })
    this._clay = new THREE.MeshStandardMaterial({ color: 0xb8bdc7, roughness: 0.85, metalness: 0 })
    this._mode = "textured"

    // Soft contact shadow: invisible ground plane at the model's feet.
    const ground = new THREE.Mesh(new THREE.PlaneGeometry(12, 12), new THREE.ShadowMaterial({ opacity: 0.3 }))
    ground.rotation.x = -Math.PI / 2
    ground.position.y = (box.min.y - center.y) * scale - 0.001
    ground.receiveShadow = true
    this.scene.add(ground)

    // Autoplay any animation clips; the toolbar's play/pause appears only
    // when the file actually has some.
    this._clock = new THREE.Clock()
    if (animations?.length) {
      this._mixer = new THREE.AnimationMixer(root)
      animations.forEach((clip) => this._mixer.clipAction(clip).play())
      this._animPaused = false
      if (this.hasAnimBtnTarget) this.animBtnTarget.classList.replace("hidden", "flex")
      this._paintAnimBtn()
    }

    this._paintRotateBtn()
    this._ro = new ResizeObserver(() => this._resize())
    this._ro.observe(canvas)
  }

  async _loadGltf(GLTFLoader) {
    const gltf = await new Promise((resolve, reject) => {
      new GLTFLoader().load(this.urlValue, resolve, (e) => this._progress(e), reject)
    })
    return { root: gltf.scene, animations: gltf.animations }
  }

  // Parse a .blend fully client-side into a THREE.Group — the same pipeline as
  // /convert (throws BLEND_UNSUPPORTED / BLEND_TOO_LARGE for files it can't
  // read). Blender is Z-up; the viewer is Y-up.
  async _loadBlend() {
    const [{ readBlend }, { extractMeshes, extractObjects }, { buildGroup }] = await Promise.all([
      import("blend/reader"),
      import("blend/mesh"),
      import("blend/to_three"),
    ])
    const bytes = await this._fetchBytes(this.urlValue)
    const blend = readBlend(bytes)
    const meshes = extractMeshes(blend)
    if (!meshes.reduce((a, m) => a + m.faceCount, 0)) throw new Error("BLEND_UNSUPPORTED: no readable faces")
    const root = buildGroup(meshes, extractObjects(blend))
    root.rotation.x = -Math.PI / 2
    return { root, animations: [] }
  }

  // fetch() with byte progress for the loading bar. Chunks are accumulated
  // rather than pre-sized: Content-Length is the wire size, which differs from
  // the decoded size if the response was compressed.
  async _fetchBytes(url) {
    const res = await fetch(url)
    if (!res.ok) throw new Error(`fetch failed: ${res.status}`)
    const total = +res.headers.get("Content-Length") || 0
    if (!res.body) return new Uint8Array(await res.arrayBuffer())
    const reader = res.body.getReader()
    const chunks = []
    let loaded = 0
    for (;;) {
      const { done, value } = await reader.read()
      if (done) break
      chunks.push(value)
      loaded += value.length
      if (total) this._progress({ lengthComputable: true, loaded: Math.min(loaded, total), total })
    }
    const buf = new Uint8Array(loaded)
    let off = 0
    for (const c of chunks) { buf.set(c, off); off += c.length }
    return buf
  }

  _progress(e) {
    if (!e.lengthComputable) return
    const pct = Math.round((e.loaded / e.total) * 100)
    if (this.hasBarTarget) this.barTarget.style.width = `${pct}%`
    if (this.hasPercentTarget) this.percentTarget.textContent = `${pct}%`
    if (this.hasHintTarget) this.hintTarget.textContent = `Loading 3D · ${pct}%`
  }

  _roomEnv() {
    if (!this._room) {
      const pmrem = new this._T.THREE.PMREMGenerator(this.renderer)
      this._room = pmrem.fromScene(new this._T.RoomEnvironment(), 0.04).texture
      pmrem.dispose()
    }
    return this._room
  }

  // Swap the IBL (and blurred backdrop) to the named environment. HDR loads
  // are cached; a stale load result is dropped if the user switched again.
  async _applyEnv(name) {
    const spec = ENVIRONMENTS[name] || ENVIRONMENTS.studio
    this._env = name
    this._paintEnvPanel()
    if (!spec.url) {
      this.scene.environment = this._roomEnv()
      this.scene.background = null   // alpha canvas, the stage's CSS gradient shows
      return
    }
    this._hdrCache ||= new Map()
    let tex = this._hdrCache.get(name)
    if (!tex) {
      try {
        tex = await new Promise((res, rej) => new this._T.RGBELoader().load(spec.url, res, undefined, rej))
      } catch (e) {
        console.warn("[blend-viewer] HDRI load failed", e)
        return
      }
      tex.mapping = this._T.THREE.EquirectangularReflectionMapping
      this._hdrCache.set(name, tex)
    }
    if (!this._alive || !this.scene || this._env !== name) return
    this.scene.environment = tex
    // Blurred, dimmed backdrop (the Studio material preview recipe). Per-env
    // levels: the dark studio wants moody; skies need more to read as skies.
    this.scene.background = tex
    this.scene.backgroundBlurriness = spec.blur
    this.scene.backgroundIntensity = spec.bg
  }

  _paintEnvPanel() {
    this.envOptionTargets.forEach((b) => {
      const on = b.dataset.env === this._env
      b.classList.toggle("bg-white/20", on)
      b.classList.toggle("text-white", on)
      b.classList.toggle("text-white/60", !on)
    })
  }

  _paintRotateBtn() {
    if (!this.hasRotateBtnTarget) return
    this.rotateBtnTarget.classList.toggle("bg-white/20", this.controls.autoRotate)
    this.rotateBtnTarget.classList.toggle("text-white", this.controls.autoRotate)
    this.rotateBtnTarget.classList.toggle("text-white/60", !this.controls.autoRotate)
  }

  _applyMode(mode) {
    this._mode = mode
    this._clay.wireframe = mode === "wireframe"
    this._meshes.forEach((m) => {
      m.material = mode === "textured" ? this._origMaterials.get(m) : this._clay
    })
    if (this.hasModeBtnTarget) {
      this.modeBtnTarget.title = `Render mode: ${mode}`
      this.modeBtnTarget.classList.toggle("bg-white/20", mode !== "textured")
      this.modeBtnTarget.classList.toggle("text-white", mode !== "textured")
      this.modeBtnTarget.classList.toggle("text-white/60", mode === "textured")
    }
  }

  _paintAnimBtn() {
    if (!this.hasAnimBtnTarget) return
    this.animBtnTarget.classList.toggle("bg-white/20", !this._animPaused)
    this.animBtnTarget.classList.toggle("text-white", !this._animPaused)
    this.animBtnTarget.classList.toggle("text-white/60", this._animPaused)
  }

  _resize() {
    const w = this.canvasTarget.clientWidth
    const h = this.canvasTarget.clientHeight
    if (!w || !h || !this.renderer) return
    this.renderer.setSize(w, h, false)
    this.camera.aspect = w / h
    this.camera.updateProjectionMatrix()
  }

  _startLoop() {
    if (this._raf || !this.renderer) return
    const tick = () => {
      this.controls.update()
      // Delta capped so a background-tab RAF suspension doesn't lurch the
      // animation forward by the whole gap on resume.
      if (this._mixer) this._mixer.update(Math.min(this._clock.getDelta(), 0.1))
      this.renderer.render(this.scene, this.camera)
      this._raf = requestAnimationFrame(tick)
    }
    this._raf = requestAnimationFrame(tick)
  }

  _stopLoop() {
    cancelAnimationFrame(this._raf)
    this._raf = null
  }
}
