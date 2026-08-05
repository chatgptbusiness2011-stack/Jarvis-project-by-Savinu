// 3D Forge model: 3D microphone with a round plastic housing, a black rubber grille, a base stand, and a flexible arm. The microphone is glossy white with a subtle tech-themed color palette, suitable for rendering in a 3D preview viewer.
// generated 2026-07-04 18:49:11
function buildObject(THREE, scene) {
    const root = new THREE.Group();
    
    // Materials
    const whitePlasticMat = new THREE.MeshPhysicalMaterial({ color: 0xf0f0f0, metalness: 0.1, roughness: 0.6 });
    const blackRubberMat = new THREE.MeshStandardMaterial({ color: 0x1a1a1a, roughness: 0.95, metalness: 0 });
    const chromeMat = new THREE.MeshStandardMaterial({ color: 0xc0c0c0, metalness: 1, roughness: 0.1 });
    const tealAccentMat = new THREE.MeshPhysicalMaterial({ color: 0x00bcd4, metalness: 0.3, roughness: 0.4 });
    const ledMat = new THREE.MeshPhysicalMaterial({ color: 0x00ff00, emissive: 0x00ff00, emissiveIntensity: 0.5, metalness: 0, roughness: 0.2 });
    
    // Geometries
    const sphereGeo = new THREE.SphereGeometry(1, 32, 32);
    const cylinderGeo = new THREE.CylinderGeometry(1, 1, 2, 32);
    const boxGeo = new THREE.BoxGeometry(0.2, 0.2, 0.2);
    const torusGeo = new THREE.TorusGeometry(0.3, 0.05, 16, 32);
    const coneGeo = new THREE.ConeGeometry(0.1, 0.3, 16);
    const capsuleGeo = new THREE.CapsuleGeometry(0.05, 0.5, 8, 16);
    const ringGeo = new THREE.RingGeometry(0.4, 0.5, 32);
    const torusKnotGeo = new THREE.TorusKnotGeometry(0.1, 0.03, 32, 8, 3, 5);
    
    // Main microphone housing - glossy white sphere base
    const housing = new THREE.Mesh(sphereGeo, whitePlasticMat);
    housing.position.set(0, 0, 0);
    root.add(housing);
    
    // Upper housing dome
    const upperDome = new THREE.Mesh(new THREE.SphereGeometry(0.7, 32, 32), whitePlasticMat);
    upperDome.position.set(0, 0.3, 0);
    root.add(upperDome);
    
    // Black rubber grille ring
    const grilleRing = new THREE.Mesh(ringGeo, blackRubberMat);
    grilleRing.rotation.x = -Math.PI / 2;
    grilleRing.position.set(0, 0.6, 0);
    root.add(grilleRing);
    
    // Inner grille detail
    const innerGrille = new THREE.Mesh(new THREE.RingGeometry(0.3, 0.4, 32), blackRubberMat);
    innerGrille.rotation.x = -Math.PI / 2;
    innerGrille.position.set(0, 0.61, 0);
    root.add(innerGrille);
    
    // LED indicator
    const led = new THREE.Mesh(new THREE.SphereGeometry(0.05, 16, 16), ledMat);
    led.position.set(0.3, 0.5, 0);
    root.add(led);
    
    // Base stand cylinder
    const baseStand = new THREE.Mesh(cylinderGeo, whitePlasticMat);
    baseStand.position.set(0, -1, 0);
    root.add(baseStand);
    
    // Base foot ring
    const baseFoot = new THREE.Mesh(torusGeo, chromeMat);
    baseFoot.position.set(0, -1.9, 0);
    root.add(baseFoot);
    
    // Flexible arm segments
    for (let i = 0; i < 4; i++) {
        const armSeg = new THREE.Mesh(capsuleGeo, whitePlasticMat);
        armSeg.position.set(1.2 + i * 0.3, -1 + i * 0.2, 0);
        armSeg.rotation.z = 0.3;
        root.add(armSeg);
    }
    
    // Arm joint connectors
    for (let i = 0; i < 3; i++) {
        const joint = new THREE.Mesh(new THREE.SphereGeometry(0.08, 16, 16), chromeMat);
        joint.position.set(1.2 + i * 0.3, -1 + i * 0.2, 0);
        root.add(joint);
    }
    
    // Panel lines on housing
    for (let i = 0; i < 8; i++) {
        const line = new THREE.Mesh(boxGeo, chromeMat);
        line.position.set(0.65 * Math.cos(i * Math.PI / 4), 0.1, 0.65 * Math.sin(i * Math.PI / 4));
        line.rotation.y = i * Math.PI / 4;
        root.add(line);
    }
    
    // Side vents
    for (let i = 0; i < 6; i++) {
        const vent = new THREE.Mesh(new THREE.CylinderGeometry(0.03, 0.03, 0.4, 8), blackRubberMat);
        vent.position.set(0.7, -0.2 + i * 0.4, 0.5);
        vent.rotation.z = Math.PI / 2;
        root.add(vent);
    }
    
    // Top control buttons
    for (let i = 0; i < 3; i++) {
        const btn = new THREE.Mesh(new THREE.CylinderGeometry(0.05, 0.05, 0.05, 16), tealAccentMat);
        btn.position.set(-0.3 + i * 0.3, 0.7, 0.2);
        root.add(btn);
    }
    
    // Bottom bolts
    for (let i = 0; i < 6; i++) {
        const bolt = new THREE.Mesh(coneGeo, chromeMat);
        bolt.position.set(0.8 * Math.cos(i * Math.PI / 3), -1.1, 0.8 * Math.sin(i * Math.PI / 3));
        bolt.rotation.x = Math.PI / 2;
        root.add(bolt);
    }
    
    // Cable
    const cable = new THREE.Mesh(new THREE.CylinderGeometry(0.03, 0.03, 1.5, 16), blackRubberMat);
    cable.position.set(-1.5, -1, 0);
    root.add(cable);
    
    // Cable strain relief
    const strainRelief = new THREE.Mesh(new THREE.ConeGeometry(0.05, 0.1, 16), chromeMat);
    strainRelief.position.set(-1.5, -1.6, 0);
    strainRelief.rotation.x = Math.PI / 2;
    root.add(strainRelief);
    
    // Handle grip
    const handle = new THREE.Mesh(torusKnotGeo, whitePlasticMat);
    handle.position.set(0, 0.8, -0.8);
    handle.rotation.x = Math.PI / 4;
    root.add(handle);
    
    // Handle support
    const handleSupport = new THREE.Mesh(new THREE.CylinderGeometry(0.05, 0.05, 0.5, 16), chromeMat);
    handleSupport.position.set(0, 0.7, -0.5);
    handleSupport.rotation.z = 0.2;
    root.add(handleSupport);
    
    // Base texture panels
    for (let i = 0; i < 4; i++) {
        const panel = new THREE.Mesh(new THREE.BoxGeometry(0.8, 0.1, 0.1), whitePlasticMat);
        panel.position.set(0.4 * Math.cos(i * Math.PI / 2), -1.4, 0.4 * Math.sin(i * Math.PI / 2));
        panel.rotation.y = i * Math.PI / 2;
        root.add(panel);
    }
    
    // Grille slits
    for (let i = 0; i < 12; i++) {
        const slit = new THREE.Mesh(new THREE.BoxGeometry(0.02, 0.3, 0.01), blackRubberMat);
        slit.position.set(0.45 * Math.cos(i * Math.PI / 6), 0.3, 0.45 * Math.sin(i * Math.PI / 6));
        slit.rotation.y = i * Math.PI / 6;
        root.add(slit);
    }
    
    // Tech accent strip
    const accentStrip = new THREE.Mesh(new THREE.BoxGeometry(1.2, 0.05, 0.05), tealAccentMat);
    accentStrip.position.set(0, 0.8, 0.6);
    root.add(accentStrip);
    
    // Upper ring trim
    const upperTrim = new THREE.Mesh(new THREE.TorusGeometry(0.65, 0.03, 8, 32), chromeMat);
    upperTrim.rotation.x = -Math.PI / 2;
    upperTrim.position.set(0, 0.65, 0);
    root.add(upperTrim);
    
    // Base decorative ring
    const baseRing = new THREE.Mesh(new THREE.TorusGeometry(1.1, 0.05, 8, 32), chromeMat);
    baseRing.rotation.x = -Math.PI / 2;
    baseRing.position.set(0, -1.5, 0);
    root.add(baseRing);
    
    // Rear connector
    const rearConn = new THREE.Mesh(new THREE.CylinderGeometry(0.1, 0.1, 0.3, 16), chromeMat);
    rearConn.position.set(0, 0.2, -0.9);
    rearConn.rotation.z = Math.PI / 2;
    root.add(rearConn);
    
    // Front logo plate
    const logoPlate = new THREE.Mesh(new THREE.BoxGeometry(0.3, 0.1, 0.02), chromeMat);
    logoPlate.position.set(0, 0.65, 0.7);
    root.add(logoPlate);
    
    return root;
}</function>