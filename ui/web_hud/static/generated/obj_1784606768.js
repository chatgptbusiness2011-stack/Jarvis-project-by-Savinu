// 3D Forge model: A realistic wizard's wand made of dark, gnarly twisted wood with intricate carvings and runic symbols etched along the shaft. The handle has a wrapped leather grip with subtle wear. The tip glows with a faint magical blue light and has a slightly tapered, organic shape. The wood has natural grain patterns, knots, and a polished finish showing rich dark brown and mahogany tones. Detailed, high-quality, realistic materials and lighting.
// generated 2026-07-21 09:37:10
function buildObject(THREE, scene) {
    const root = new THREE.Group();

    // --- MATERIALS ---
    const matDarkWood = new THREE.MeshPhysicalMaterial({
        color: 0x2b160a,
        roughness: 0.3,
        metalness: 0.1,
        clearcoat: 1.0,
        clearcoatRoughness: 0.1,
        emissive: 0x000000
    });

    const matMahogany = new THREE.MeshPhysicalMaterial({
        color: 0x4e1a1a,
        roughness: 0.4,
        metalness: 0.0,
        clearcoat: 0.8
    });

    const matLeather = new THREE.MeshStandardMaterial({
        color: 0x3d2b1f,
        roughness: 0.9,
        metalness: 0.0
    });

    const matGlow = new THREE.MeshStandardMaterial({
        color: 0x00ffff,
        emissive: 0x00ffff,
        emissiveIntensity: 2.0,
        transparent: true,
        opacity: 0.8
    });

    const matRune = new THREE.MeshStandardMaterial({
        color: 0x00ffff,
        emissive: 0x00ffff,
        emissiveIntensity: 5.0
    });

    // --- GEOMETRIES ---
    const shaftGeom = new THREE.CylinderGeometry(0.04, 0.05, 3, 12);
    const tipGeom = new THREE.ConeGeometry(0.05, 0.4, 12);
    const handleBaseGeom = new THREE.CylinderGeometry(0.06, 0.06, 0.8, 16);
    const ringGeom = new THREE.TorusGeometry(0.065, 0.01, 12, 24);
    const knotGeom = new THREE.SphereGeometry(0.04, 8, 8);

    // --- MAIN SHAFT (The Gnarly Wood) ---
    const wandBody = new THREE.Group();
    wandBody.position.y = 1.5;

    // Core Shaft
    const core = new THREE.Mesh(shaftGeom, matDarkWood);
    core.rotation.z = 0.05;
    wandBody.add(core);

    // Add "Gnarly" Knots and Twists
    for (let i = 0; i < 12; i++) {
        const knot = new THREE.Mesh(knotGeom, matMahogany);
        const yPos = -1.4 + (i * 0.25);
        const rotZ = (Math.random() - 0.5) * 0.5;
        const rotY = (Math.random() - 0.5) * 0.5;
        knot.position.set(Math.sin(i) * 0.02, yPos, Math.cos(i) * 0.02);
        knot.rotation.set(rotZ, rotY, 0);
        knot.scale.set(1, 1.5, 1);
        wandBody.add(knot);
    }

    // Runes (Small glowing segments along the shaft)
    for (let i = 0; i < 15; i++) {
        const rune = new THREE.Mesh(new THREE.BoxGeometry(0.02, 0.01, 0.05), matRune);
        const yPos = -1.3 + (i * 0.18);
        rune.position.set(0, yPos, 0.04);
        rune.rotation.y = Math.PI / 4;
        wandBody.add(rune);
    }

    // --- THE TIP (Magical Glow) ---
    const tipGroup = new THREE.Group();
    tipGroup.position.y = 1.5; // Relative to wandBody (top of shaft)
    
    const tipMesh = new THREE.Mesh(tipGeom, matDarkWood);
    tipMesh.position.y = 1.7;
    tipMesh.rotation.z = 0.05;
    tipGroup.add(tipMesh);

    const glowSphere = new THREE.Mesh(new THREE.SphereGeometry(0.04, 16, 16), matGlow);
    glowSphere.position.set(0, 1.9, 0);
    tipGroup.add(glowSphere);
    
    wandBody.add(tipGroup);

    // --- THE HANDLE (Leather Wrap) ---
    const handleGroup = new THREE.Group();
    handleGroup.position.y = -0.4;

    // Base Wood
    const handleWood = new THREE.Mesh(handleBaseGeom, matDarkWood);
    handleGroup.add(handleWood);

    // Leather Wraps (Individual rings to simulate texture)
    for (let i = 0; i < 10; i++) {
        const wrap = new THREE.Mesh(new THREE.TorusGeometry(0.062, 0.015, 8, 12), matLeather);
        const yPos = -0.4 + (i * 0.07);
        wrap.position.set(0, yPos, 0);
        wrap.rotation.x = Math.PI / 2;
        handleGroup.add(wrap);
    }

    // Decorative Metal Rings at ends of handle
    const ringTop = new THREE.Mesh(ringGeom, new THREE.MeshStandardMaterial({ color: 0x888888, metalness: 1, roughness: 0.2 }));
    ringTop.position.y = 0.4;
    handleGroup.add(ringTop);

    const ringBottom = new THREE.Mesh(ringGeom, new THREE.MeshStandardMaterial({ color: 0x888888, metalness: 1, roughness: 0.2 }));
    ringBottom.position.y = -0.4;
    handleGroup.add(ringBottom);

    wandBody.add(handleGroup);

    // --- FINAL ASSEMBLY ---
    root.add(wandBody);

    return root;
}