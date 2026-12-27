/**
 * Sleek Futuristic 3D AI Fintech Robot Assistant (Three.js)
 * - White ceramic & dark gunmetal metallic chassis with neon cyan visor
 * - Smooth floating, breathing chest core glow, blinking, slight head turns
 * - Head & eyes track mouse and touch/finger
 * - Waves on app open
 * - Explicit state reactions:
 *   - listening: pulsing 3D sound wave rings
 *   - thinking: rotating orbital halo ring
 *   - success: articulated 3D thumbs-up gesture
 *   - error / alert: distinct horizontal head shake
 * - Rotating 3D Rupee (₹) coins, orbital rings & ambient particles
 * - Low-end GPU optimized & respects prefers-reduced-motion
 */
window.Robot3D = (() => {
  let scene, camera, renderer;
  let robotRoot, headGroup, torsoGroup;
  let leftArmGroup, rightArmGroup, rightForearmGroup, rightThumbMesh;
  let leftEye, rightEye, visorMesh, chestCore, ringPrimary, ringSecondary;
  let thinkingHalo, soundWaveGroup, soundWaves = [];
  let faceScanRing, faceScanLine;
  let eyeMaterial, coreMaterial, visorMaterial, thinkingMat;
  let rupeeCoins = [];
  let particlesPoints = null;

  let containerEl = null;
  let speechBadgeEl = null;
  let mood = "wave";
  let moodTimer = 0;
  let waveActiveUntil = 3.0;
  let wavePhase = 0;
  let nextBlinkAt = 2.2;
  let blinkProgress = -1;
  let pointerX = 0;
  let pointerY = 0;
  let clock = null;
  let animFrameId = null;
  let initialized = false;
  let reducedMotion = false;

  const MOOD_CONFIG = {
    idle: {
      color: 0x00f0ff,
      visorTint: 0x051428,
      label: "AI Core Online • Ready",
    },
    wave: {
      color: 0x22d3ee,
      visorTint: 0x061b33,
      label: "Hello • Secure UPI Assistant Ready",
    },
    listening: {
      color: 0x38bdf8,
      visorTint: 0x07203d,
      label: "Listening • Voice Recognition Active",
    },
    thinking: {
      color: 0x818cf8,
      visorTint: 0x111538,
      label: "Processing • Verifying Details",
    },
    scanning: {
      color: 0x00f0ff,
      visorTint: 0x06203a,
      label: "Scanning • Validating UPI QR",
    },
    face_scan: {
      color: 0x00f0ff,
      visorTint: 0x072642,
      label: "Scanning Face • Look at AURA",
    },
    success: {
      color: 0x10b981,
      visorTint: 0x05241c,
      label: "Verified • Action Complete",
    },
    error: {
      color: 0xef4444,
      visorTint: 0x2a0a12,
      label: "Security Guard • Action Blocked",
    },
  };

  function createRupeeTexture(THREE) {
    const canvas = document.createElement("canvas");
    canvas.width = 128;
    canvas.height = 128;
    const ctx = canvas.getContext("2d");

    const grad = ctx.createRadialGradient(64, 64, 10, 64, 64, 60);
    grad.addColorStop(0, "#38bdf8");
    grad.addColorStop(0.55, "#0284c7");
    grad.addColorStop(1, "#1e1b4b");
    ctx.fillStyle = grad;
    ctx.beginPath();
    ctx.arc(64, 64, 60, 0, Math.PI * 2);
    ctx.fill();

    ctx.strokeStyle = "#bae6fd";
    ctx.lineWidth = 6;
    ctx.beginPath();
    ctx.arc(64, 64, 52, 0, Math.PI * 2);
    ctx.stroke();

    ctx.fillStyle = "#f8fafc";
    ctx.font = "bold 66px Segoe UI, sans-serif";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText("₹", 64, 68);

    const tex = new THREE.CanvasTexture(canvas);
    tex.needsUpdate = true;
    return tex;
  }

  function init(containerId, badgeId) {
    containerEl = document.getElementById(containerId);
    speechBadgeEl = document.getElementById(badgeId);
    if (!containerEl || initialized) return;

    const motionQuery = window.matchMedia
      ? window.matchMedia("(prefers-reduced-motion: reduce)")
      : null;
    reducedMotion = Boolean(motionQuery && motionQuery.matches);
    if (motionQuery && motionQuery.addEventListener) {
      motionQuery.addEventListener("change", (e) => {
        reducedMotion = e.matches;
        if (reducedMotion && renderer && scene && camera) {
          renderStaticPose();
        } else if (!reducedMotion && !animFrameId) {
          animate();
        }
      });
    }

    if (typeof window.THREE === "undefined") {
      renderFallbackRobot(containerEl);
      initialized = true;
      return;
    }

    try {
      const THREE = window.THREE;
      const width = containerEl.clientWidth || 380;
      const height = containerEl.clientHeight || 340;

      scene = new THREE.Scene();
      camera = new THREE.PerspectiveCamera(36, width / height, 0.1, 60);
      camera.position.set(0, 0.48, 5.25);

      renderer = new THREE.WebGLRenderer({
        antialias: true,
        alpha: true,
        powerPreference: "low-power",
      });
      // Cap pixel ratio at 1.5 for smooth performance on low-end laptops
      renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.5));
      renderer.setSize(width, height);
      renderer.toneMapping = THREE.ACESFilmicToneMapping;
      renderer.toneMappingExposure = 1.15;

      containerEl.innerHTML = "";
      containerEl.appendChild(renderer.domElement);

      setupLighting(THREE);
      buildRobot(THREE);
      buildCoinsAndParticles(THREE);

      clock = new THREE.Clock();

      window.addEventListener("pointermove", onPointerMove, { passive: true });
      window.addEventListener(
        "touchmove",
        (e) => {
          if (e.touches && e.touches[0]) {
            onPointerMove(e.touches[0]);
          }
        },
        { passive: true }
      );
      window.addEventListener("resize", onResize, { passive: true });
      document.addEventListener("visibilitychange", () => {
        if (!document.hidden && !reducedMotion && clock) {
          clock.getDelta();
        }
      });
      containerEl.addEventListener("click", () =>
        triggerWave("AI Core Online • Ready to assist in 6 languages.")
      );

      initialized = true;
      setMood("wave", "Hello • Secure UPI Assistant Ready");
      if (reducedMotion) {
        renderStaticPose();
      } else {
        animate();
      }
    } catch (err) {
      renderFallbackRobot(containerEl);
      initialized = true;
    }
  }

  function setupLighting(THREE) {
    const hemi = new THREE.HemisphereLight(0xcffafe, 0x0f172a, 1.15);
    scene.add(hemi);

    const keyLight = new THREE.DirectionalLight(0xf0f9ff, 1.85);
    keyLight.position.set(3.2, 5.0, 4.2);
    scene.add(keyLight);

    const cyanRim = new THREE.PointLight(0x00f0ff, 2.8, 12);
    cyanRim.position.set(-3.0, 1.6, 2.0);
    scene.add(cyanRim);

    const violetRim = new THREE.PointLight(0x818cf8, 2.6, 12);
    violetRim.position.set(3.0, 1.2, -1.5);
    scene.add(violetRim);
  }

  function buildRobot(THREE) {
    robotRoot = new THREE.Group();
    scene.add(robotRoot);

    // Sleek white ceramic + dark metallic gunmetal materials
    const whiteMetallicMat = new THREE.MeshStandardMaterial({
      color: 0xf1f5f9,
      metalness: 0.42,
      roughness: 0.2,
    });

    const darkMetalMat = new THREE.MeshStandardMaterial({
      color: 0x0f172a,
      metalness: 0.82,
      roughness: 0.28,
    });

    const trimMetalMat = new THREE.MeshStandardMaterial({
      color: 0x334155,
      metalness: 0.78,
      roughness: 0.24,
    });

    visorMaterial = new THREE.MeshStandardMaterial({
      color: 0x051428,
      metalness: 0.35,
      roughness: 0.1,
      emissive: 0x03182e,
      emissiveIntensity: 0.65,
    });

    eyeMaterial = new THREE.MeshStandardMaterial({
      color: 0x00f0ff,
      emissive: 0x00f0ff,
      emissiveIntensity: 2.1,
      roughness: 0.1,
    });

    coreMaterial = new THREE.MeshStandardMaterial({
      color: 0x00f0ff,
      emissive: 0x00f0ff,
      emissiveIntensity: 1.5,
      roughness: 0.15,
    });

    // ---- TORSO (sculpted sleek upper armor + dark metallic core waist) ----
    torsoGroup = new THREE.Group();
    robotRoot.add(torsoGroup);

    const chestGeo = new THREE.CylinderGeometry(0.56, 0.38, 0.84, 24);
    chestGeo.scale(1.12, 1.0, 0.76);
    const chest = new THREE.Mesh(chestGeo, whiteMetallicMat);
    chest.position.y = 0.08;
    torsoGroup.add(chest);

    const collarPlate = new THREE.Mesh(
      new THREE.CylinderGeometry(0.42, 0.56, 0.22, 24),
      darkMetalMat
    );
    collarPlate.scale.set(1.08, 1.0, 0.78);
    collarPlate.position.y = 0.54;
    torsoGroup.add(collarPlate);

    const waist = new THREE.Mesh(
      new THREE.CylinderGeometry(0.32, 0.22, 0.42, 20),
      darkMetalMat
    );
    waist.position.y = -0.52;
    torsoGroup.add(waist);

    const thrusterBase = new THREE.Mesh(
      new THREE.TorusGeometry(0.22, 0.032, 12, 28),
      coreMaterial
    );
    thrusterBase.rotation.x = Math.PI / 2;
    thrusterBase.position.y = -0.74;
    torsoGroup.add(thrusterBase);

    // Breathing neon chest core
    const reactorTrim = new THREE.Mesh(
      new THREE.TorusGeometry(0.17, 0.025, 12, 28),
      trimMetalMat
    );
    reactorTrim.position.set(0, 0.16, 0.42);
    torsoGroup.add(reactorTrim);

    chestCore = new THREE.Mesh(
      new THREE.CylinderGeometry(0.13, 0.13, 0.04, 24),
      coreMaterial
    );
    chestCore.rotation.x = Math.PI / 2;
    chestCore.position.set(0, 0.16, 0.42);
    torsoGroup.add(chestCore);

    // Neck
    const neck = new THREE.Mesh(
      new THREE.CylinderGeometry(0.14, 0.18, 0.22, 18),
      darkMetalMat
    );
    neck.position.y = 0.74;
    torsoGroup.add(neck);

    // ---- HEAD (angular sleek helmet + neon cyan visor) ----
    headGroup = new THREE.Group();
    headGroup.position.set(0, 1.12, 0);
    robotRoot.add(headGroup);

    const headGeo = new THREE.SphereGeometry(0.5, 24, 20);
    headGeo.scale(1.16, 0.92, 0.98);
    const helmet = new THREE.Mesh(headGeo, whiteMetallicMat);
    headGroup.add(helmet);

    // Dark metallic side temples
    [-1, 1].forEach((side) => {
      const ear = new THREE.Mesh(
        new THREE.CylinderGeometry(0.13, 0.13, 0.1, 18),
        darkMetalMat
      );
      ear.rotation.z = Math.PI / 2;
      ear.position.set(side * 0.59, 0.02, 0);
      headGroup.add(ear);

      const earRing = new THREE.Mesh(
        new THREE.TorusGeometry(0.1, 0.015, 10, 20),
        eyeMaterial
      );
      earRing.rotation.y = Math.PI / 2;
      earRing.position.set(side * 0.645, 0.02, 0);
      headGroup.add(earRing);
    });

    // Sleek headset band & voice mic accent
    const headBand = new THREE.Mesh(
      new THREE.TorusGeometry(0.58, 0.024, 10, 32, Math.PI),
      darkMetalMat
    );
    headBand.position.set(0, 0.06, 0);
    headGroup.add(headBand);

    const micBoom = new THREE.Mesh(
      new THREE.CylinderGeometry(0.012, 0.012, 0.34, 8),
      trimMetalMat
    );
    micBoom.rotation.z = 1.05;
    micBoom.rotation.y = -0.55;
    micBoom.position.set(-0.44, -0.14, 0.32);
    headGroup.add(micBoom);

    const micTip = new THREE.Mesh(
      new THREE.SphereGeometry(0.032, 10, 10),
      eyeMaterial
    );
    micTip.position.set(-0.28, -0.22, 0.44);
    headGroup.add(micTip);

    // Sleek neon cyan visor
    const visorGeo = new THREE.BoxGeometry(0.76, 0.34, 0.24);
    const visorBack = new THREE.Mesh(visorGeo, darkMetalMat);
    visorBack.position.set(0, 0.02, 0.37);
    headGroup.add(visorBack);

    visorMesh = new THREE.Mesh(
      new THREE.PlaneGeometry(0.68, 0.26),
      visorMaterial
    );
    visorMesh.position.set(0, 0.02, 0.495);
    headGroup.add(visorMesh);

    const visorFrame = new THREE.Mesh(
      new THREE.BoxGeometry(0.72, 0.3, 0.02),
      eyeMaterial
    );
    visorFrame.position.set(0, 0.02, 0.482);
    headGroup.add(visorFrame);

    // Crisp glowing cyan eyes (follow mouse/finger inside visor!)
    const eyeGeo = new THREE.BoxGeometry(0.12, 0.14, 0.03);
    leftEye = new THREE.Mesh(eyeGeo, eyeMaterial);
    leftEye.position.set(-0.16, 0.03, 0.505);
    headGroup.add(leftEye);

    rightEye = new THREE.Mesh(eyeGeo, eyeMaterial);
    rightEye.position.set(0.16, 0.03, 0.505);
    headGroup.add(rightEye);

    // 3D Face-Scan Ring & Sweeping Visor Scan Line (visible during face_scan)
    faceScanRing = new THREE.Mesh(
      new THREE.TorusGeometry(0.66, 0.018, 10, 40),
      new THREE.MeshBasicMaterial({ color: 0x00f0ff, transparent: true, opacity: 0.88 })
    );
    faceScanRing.position.set(0, 0.02, 0.42);
    faceScanRing.visible = false;
    headGroup.add(faceScanRing);

    faceScanLine = new THREE.Mesh(
      new THREE.BoxGeometry(0.7, 0.022, 0.03),
      new THREE.MeshBasicMaterial({ color: 0x38bdf8, transparent: true, opacity: 0.95 })
    );
    faceScanLine.position.set(0, 0.02, 0.525);
    faceScanLine.visible = false;
    headGroup.add(faceScanLine);

    // Listening sound-wave rings (around head, visible during listening)
    soundWaveGroup = new THREE.Group();
    soundWaveGroup.visible = false;
    headGroup.add(soundWaveGroup);
    for (let i = 0; i < 3; i++) {
      const waveRing = new THREE.Mesh(
        new THREE.TorusGeometry(0.62 + i * 0.14, 0.012, 8, 32),
        new THREE.MeshBasicMaterial({
          color: 0x38bdf8,
          transparent: true,
          opacity: 0.7 - i * 0.18,
        })
      );
      waveRing.userData = { index: i };
      soundWaveGroup.add(waveRing);
      soundWaves.push(waveRing);
    }

    // Thinking rotating halo ring (visible during thinking)
    thinkingMat = new THREE.MeshBasicMaterial({
      color: 0x818cf8,
      transparent: true,
      opacity: 0.85,
    });
    thinkingHalo = new THREE.Mesh(
      new THREE.TorusGeometry(0.72, 0.024, 10, 40, Math.PI * 1.35),
      thinkingMat
    );
    thinkingHalo.rotation.x = Math.PI * 0.42;
    thinkingHalo.position.set(0, 0.52, 0);
    thinkingHalo.visible = false;
    headGroup.add(thinkingHalo);

    // ---- ARMS (Articulated for wave & thumbs-up!) ----
    leftArmGroup = new THREE.Group();
    leftArmGroup.position.set(-0.72, 0.36, 0);
    torsoGroup.add(leftArmGroup);

    leftArmGroup.add(new THREE.Mesh(new THREE.SphereGeometry(0.12, 16, 16), darkMetalMat));
    const leftUpper = new THREE.Mesh(
      new THREE.CylinderGeometry(0.085, 0.075, 0.46, 16),
      whiteMetallicMat
    );
    leftUpper.position.set(-0.07, -0.25, 0.03);
    leftUpper.rotation.z = -0.18;
    leftArmGroup.add(leftUpper);
    const leftHand = new THREE.Mesh(
      new THREE.BoxGeometry(0.14, 0.16, 0.09),
      darkMetalMat
    );
    leftHand.position.set(-0.12, -0.52, 0.06);
    leftArmGroup.add(leftHand);

    // Right arm (wave + thumbs up!)
    rightArmGroup = new THREE.Group();
    rightArmGroup.position.set(0.72, 0.36, 0);
    torsoGroup.add(rightArmGroup);

    rightArmGroup.add(new THREE.Mesh(new THREE.SphereGeometry(0.12, 16, 16), darkMetalMat));
    const rightUpper = new THREE.Mesh(
      new THREE.CylinderGeometry(0.085, 0.075, 0.38, 16),
      whiteMetallicMat
    );
    rightUpper.position.set(0.07, -0.2, 0.03);
    rightUpper.rotation.z = 0.22;
    rightArmGroup.add(rightUpper);

    rightForearmGroup = new THREE.Group();
    rightForearmGroup.position.set(0.13, -0.4, 0.05);
    rightArmGroup.add(rightForearmGroup);

    rightForearmGroup.add(new THREE.Mesh(new THREE.SphereGeometry(0.085, 14, 14), darkMetalMat));
    const rightForearm = new THREE.Mesh(
      new THREE.CylinderGeometry(0.078, 0.068, 0.34, 16),
      whiteMetallicMat
    );
    rightForearm.position.set(0.02, -0.18, 0.05);
    rightForearmGroup.add(rightForearm);

    const rightFist = new THREE.Mesh(
      new THREE.BoxGeometry(0.15, 0.14, 0.11),
      darkMetalMat
    );
    rightFist.position.set(0.03, -0.39, 0.08);
    rightForearmGroup.add(rightFist);

    // Articulated thumb for Thumbs-Up success reaction!
    rightThumbMesh = new THREE.Mesh(
      new THREE.CylinderGeometry(0.026, 0.028, 0.14, 12),
      eyeMaterial
    );
    rightThumbMesh.position.set(0.03, -0.31, 0.13);
    rightThumbMesh.visible = false;
    rightForearmGroup.add(rightThumbMesh);

    // Sleek Orbit Rings
    ringPrimary = new THREE.Mesh(
      new THREE.TorusGeometry(1.34, 0.013, 10, 56),
      new THREE.MeshBasicMaterial({ color: 0x00f0ff, transparent: true, opacity: 0.42 })
    );
    ringPrimary.rotation.x = Math.PI * 0.43;
    ringPrimary.position.y = -0.12;
    scene.add(ringPrimary);

    ringSecondary = new THREE.Mesh(
      new THREE.TorusGeometry(1.62, 0.01, 10, 56),
      new THREE.MeshBasicMaterial({ color: 0x818cf8, transparent: true, opacity: 0.35 })
    );
    ringSecondary.rotation.x = Math.PI * 0.56;
    ringSecondary.rotation.y = 0.32;
    ringSecondary.position.y = -0.22;
    scene.add(ringSecondary);

    // Glowing cyan hover floor ring beneath the robot
    const floorRing = new THREE.Mesh(
      new THREE.TorusGeometry(0.82, 0.024, 10, 44),
      new THREE.MeshBasicMaterial({ color: 0x00f0ff, transparent: true, opacity: 0.72 })
    );
    floorRing.rotation.x = Math.PI / 2;
    floorRing.position.y = -1.18;
    scene.add(floorRing);
  }

  function buildCoinsAndParticles(THREE) {
    const rupeeTex = createRupeeTexture(THREE);
    const goldEdgeMat = new THREE.MeshStandardMaterial({
      color: 0xf59e0b,
      metalness: 0.85,
      roughness: 0.2,
    });
    const cyanEdgeMat = new THREE.MeshStandardMaterial({
      color: 0x38bdf8,
      metalness: 0.82,
      roughness: 0.22,
    });
    const coinFaceMat = new THREE.MeshStandardMaterial({
      map: rupeeTex,
      metalness: 0.45,
      roughness: 0.24,
      emissive: 0x0ea5e9,
      emissiveIntensity: 0.32,
    });
    const coinGeo = new THREE.CylinderGeometry(0.2, 0.2, 0.044, 24);

    // 6 orbiting money coins circling around the AI robot at tilted 3D orbital planes
    const orbitSpecs = [
      { radius: 1.48, baseY: 0.35, tiltY: 0.42, speed: 0.72, phase: 0.0, gold: true },
      { radius: 1.62, baseY: -0.1, tiltY: -0.35, speed: 0.62, phase: 1.05, gold: false },
      { radius: 1.78, baseY: 0.62, tiltY: 0.28, speed: 0.54, phase: 2.1, gold: true },
      { radius: 1.52, baseY: -0.38, tiltY: 0.48, speed: 0.68, phase: 3.14, gold: false },
      { radius: 1.85, baseY: 0.15, tiltY: -0.45, speed: 0.5, phase: 4.2, gold: true },
      { radius: 1.68, baseY: 0.48, tiltY: -0.22, speed: 0.6, phase: 5.25, gold: false },
    ];

    rupeeCoins = orbitSpecs.map((spec) => {
      const mats = [spec.gold ? goldEdgeMat : cyanEdgeMat, coinFaceMat, coinFaceMat];
      const coin = new THREE.Mesh(coinGeo, mats);
      coin.rotation.x = Math.PI / 2;
      coin.userData = spec;
      const angle = spec.phase;
      coin.position.set(
        Math.cos(angle) * spec.radius,
        spec.baseY + Math.sin(angle) * spec.tiltY,
        Math.sin(angle) * spec.radius * 0.75
      );
      scene.add(coin);
      return coin;
    });

    // Subtle 3D background particles (capped at 48 for low-end laptop smoothness)
    const count = 48;
    const positions = new Float32Array(count * 3);
    for (let i = 0; i < count; i++) {
      positions[i * 3] = (Math.random() - 0.5) * 8.5;
      positions[i * 3 + 1] = (Math.random() - 0.5) * 5.2;
      positions[i * 3 + 2] = -1.5 - Math.random() * 2.5;
    }
    const pGeo = new THREE.BufferGeometry();
    pGeo.setAttribute("position", new THREE.BufferAttribute(positions, 3));
    const pMat = new THREE.PointsMaterial({
      color: 0x7dd3fc,
      size: 0.045,
      transparent: true,
      opacity: 0.55,
    });
    particlesPoints = new THREE.Points(pGeo, pMat);
    scene.add(particlesPoints);
  }

  function onPointerMove(e) {
    pointerX = Math.max(-1, Math.min(1, (e.clientX / window.innerWidth) * 2 - 1));
    pointerY = Math.max(-1, Math.min(1, -(e.clientY / window.innerHeight) * 2 + 1));
    if (reducedMotion) renderStaticPose();
  }

  function onResize() {
    if (!containerEl || !renderer || !camera) return;
    const width = containerEl.clientWidth || 380;
    const height = containerEl.clientHeight || 340;
    camera.aspect = width / height;
    camera.updateProjectionMatrix();
    renderer.setSize(width, height);
    if (reducedMotion) renderStaticPose();
  }

  function setMood(newMood, customMessage = null) {
    const normalized = newMood === "alert" ? "error" : newMood === "happy" ? "success" : newMood;
    mood = MOOD_CONFIG[normalized] ? normalized : "idle";
    moodTimer = 0;
    const cfg = MOOD_CONFIG[mood];

    if (eyeMaterial) {
      eyeMaterial.color.setHex(cfg.color);
      eyeMaterial.emissive.setHex(cfg.color);
    }
    if (visorMaterial) {
      visorMaterial.emissive.setHex(cfg.visorTint);
    }
    if (coreMaterial) {
      coreMaterial.color.setHex(cfg.color);
      coreMaterial.emissive.setHex(cfg.color);
    }
    if (soundWaveGroup) {
      soundWaveGroup.visible = mood === "listening";
    }
    if (thinkingHalo) {
      thinkingHalo.visible = mood === "thinking";
    }
    if (rightThumbMesh) {
      rightThumbMesh.visible = mood === "success";
    }
    if (faceScanRing) {
      faceScanRing.visible = mood === "face_scan";
    }
    if (faceScanLine) {
      faceScanLine.visible = mood === "face_scan";
    }
    if (speechBadgeEl) {
      speechBadgeEl.textContent = customMessage || cfg.label;
    }
    if (reducedMotion) renderStaticPose();
  }

  function triggerWave(message = "Hello • Secure UPI Assistant Ready") {
    waveActiveUntil = clock ? clock.getElapsedTime() + 2.8 : 2.8;
    setMood("wave", message);
  }

  function renderStaticPose() {
    if (!renderer || !scene || !camera || !headGroup) return;
    headGroup.rotation.set(-pointerY * 0.12, pointerX * 0.22, 0);
    leftEye.position.x = -0.16 + pointerX * 0.035;
    rightEye.position.x = 0.16 + pointerX * 0.035;
    leftEye.position.y = 0.03 + pointerY * 0.025;
    rightEye.position.y = 0.03 + pointerY * 0.025;
    renderer.render(scene, camera);
  }

  function animate() {
    if (reducedMotion) {
      animFrameId = null;
      return;
    }
    animFrameId = requestAnimationFrame(animate);
    if (document.hidden || !clock || !renderer || !scene || !camera) return;

    const dt = Math.min(clock.getDelta(), 0.05);
    const t = clock.getElapsedTime();
    moodTimer += dt;

    if (mood === "success" && moodTimer > 4.2) setMood("idle");
    if (mood === "error" && moodTimer > 3.6) setMood("idle");
    if (mood === "wave" && t > waveActiveUntil) setMood("idle");

    // Smooth floating & breathing chest glow
    robotRoot.position.y = Math.sin(t * 1.9) * 0.1;
    robotRoot.rotation.y += (pointerX * 0.2 - robotRoot.rotation.y) * 0.05;
    if (coreMaterial) {
      coreMaterial.emissiveIntensity = 1.25 + Math.sin(t * 2.8) * 0.55;
    }

    // Head follows mouse/finger (or locks straight at user during face_scan!)
    const isFaceScan = mood === "face_scan";
    const organicTurn = isFaceScan ? 0 : Math.sin(t * 0.75) * 0.07;
    const errorShake =
      mood === "error" && moodTimer < 1.3
        ? Math.sin(moodTimer * 24) * 0.28 * (1 - moodTimer / 1.3)
        : 0;
    const targetHeadY = isFaceScan ? 0 : pointerX * 0.3 + organicTurn + errorShake;
    const targetHeadX = isFaceScan ? 0 : -pointerY * 0.16 + (mood === "listening" ? 0.06 : 0);
    const targetHeadZ = isFaceScan ? 0 : mood === "thinking" ? 0.09 : Math.sin(t * 0.65) * 0.03;

    if (isFaceScan) {
      robotRoot.rotation.y += (0 - robotRoot.rotation.y) * 0.18;
    }

    headGroup.rotation.y += (targetHeadY - headGroup.rotation.y) * 0.14;
    headGroup.rotation.x += (targetHeadX - headGroup.rotation.x) * 0.14;
    headGroup.rotation.z += (targetHeadZ - headGroup.rotation.z) * 0.12;

    // Eyes track mouse/finger (or look directly at user during face_scan)
    const eyeOffX = isFaceScan ? 0 : pointerX * 0.038;
    const eyeOffY = isFaceScan ? 0 : pointerY * 0.025;
    leftEye.position.x = -0.16 + eyeOffX;
    rightEye.position.x = 0.16 + eyeOffX;
    leftEye.position.y = 0.03 + eyeOffY;
    rightEye.position.y = 0.03 + eyeOffY;

    if (isFaceScan && faceScanRing && faceScanLine) {
      const s = 0.96 + Math.sin(t * 5.0) * 0.06;
      faceScanRing.scale.set(s, s, 1);
      faceScanRing.rotation.z = t * 1.8;
      faceScanLine.position.y = 0.02 + Math.sin(t * 4.8) * 0.12;
    }

    if (t >= nextBlinkAt && blinkProgress < 0) {
      blinkProgress = 0;
      nextBlinkAt = t + 2.4 + Math.random() * 3.0;
    }
    let eyeScaleY = mood === "success" ? 0.85 : 1.0;
    if (blinkProgress >= 0) {
      blinkProgress += dt * 9.5;
      if (blinkProgress >= Math.PI) {
        blinkProgress = -1;
      } else {
        eyeScaleY *= Math.max(0.08, 1 - Math.sin(blinkProgress));
      }
    }
    leftEye.scale.y = eyeScaleY;
    rightEye.scale.y = eyeScaleY;

    // Listening sound waves animation
    if (soundWaveGroup && soundWaveGroup.visible) {
      for (const ring of soundWaves) {
        const phase = (t * 2.2 + ring.userData.index * 0.35) % 1;
        const s = 0.88 + phase * 0.48;
        ring.scale.set(s, s, 1);
        ring.material.opacity = (1 - phase) * 0.72;
      }
    }

    // Thinking rotating ring animation
    if (thinkingHalo && thinkingHalo.visible) {
      thinkingHalo.rotation.z = t * 4.2;
    }

    // Arm animations: Wave on open, Thumbs Up on success, subtle idle float
    if (mood === "success") {
      rightArmGroup.rotation.z += (1.15 - rightArmGroup.rotation.z) * 0.14;
      rightArmGroup.rotation.x += (-0.55 - rightArmGroup.rotation.x) * 0.14;
      rightForearmGroup.rotation.z += (0.35 - rightForearmGroup.rotation.z) * 0.14;
      leftArmGroup.rotation.z = -0.12 + Math.sin(t * 1.8) * 0.05;
    } else if (t < waveActiveUntil) {
      wavePhase += dt * 7.2;
      rightArmGroup.rotation.z += (2.32 - rightArmGroup.rotation.z) * 0.14;
      rightArmGroup.rotation.x += (-0.22 - rightArmGroup.rotation.x) * 0.14;
      rightForearmGroup.rotation.z = Math.sin(wavePhase) * 0.42;
      leftArmGroup.rotation.z = -0.12 + Math.sin(t * 1.8) * 0.05;
    } else {
      rightArmGroup.rotation.z += (0.06 + Math.sin(t * 1.6) * 0.05 - rightArmGroup.rotation.z) * 0.08;
      rightArmGroup.rotation.x += (0 - rightArmGroup.rotation.x) * 0.08;
      rightForearmGroup.rotation.z += (0.06 - rightForearmGroup.rotation.z) * 0.08;
      leftArmGroup.rotation.z = -0.08 - Math.sin(t * 1.6) * 0.05;
    }

    // Orbit rings + rotating 3D Rupee (₹) coins + gentle particle drift
    ringPrimary.rotation.z = t * 0.34;
    ringSecondary.rotation.z = -t * 0.24;

    for (const coin of rupeeCoins) {
      const d = coin.userData;
      const angle = t * d.speed + d.phase;
      coin.position.x = Math.cos(angle) * d.radius;
      coin.position.z = Math.sin(angle) * d.radius * 0.75;
      coin.position.y = d.baseY + Math.sin(angle) * d.tiltY + Math.sin(t * 1.8 + d.phase) * 0.06;
      coin.rotation.z = t * 1.9 + d.phase;
      coin.rotation.y = Math.sin(t * 0.9 + d.phase) * 0.28;
    }

    if (particlesPoints) {
      particlesPoints.rotation.y = Math.sin(t * 0.15) * 0.12;
      particlesPoints.position.y = Math.sin(t * 0.4) * 0.08;
    }

    renderer.render(scene, camera);
  }

  function renderFallbackRobot(el) {
    el.innerHTML = `
      <div class="robot-fallback">
        <div class="robot-fallback-halo"></div>
        <div class="robot-fallback-body">
          <div class="robot-fallback-head">
            <div class="robot-fallback-visor">
              <span class="fb-eye"></span>
              <span class="fb-eye"></span>
            </div>
          </div>
          <div class="robot-fallback-core">₹AI</div>
        </div>
      </div>
    `;
  }

  return {
    init,
    setMood,
    triggerWave,
  };
})();
