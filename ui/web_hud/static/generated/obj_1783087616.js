// 3D Forge model: a vintage brass telescope on a wooden tripod
// generated 2026-07-03 19:36:56
function buildObject(THREE, scene) {
    const root = new THREE.Group();
    
    // Telescope barrel
    const barrel = new THREE.CylinderGeometry(0.8, 3, 10, 32);
    barrel.rotation.x = Math.PI / 2;
    barrel.position.y = 0;
    const barrelMaterial = new THREE.MeshStandardMaterial({ color: 0x8B4513, metalness: 0.7, roughness: 0.4 });
    barrel.scale.x = 0.6;
    barrel.scale.y = 0.6;
    barrel.scale.z = 0.5;
    const barrelMesh = new THREE.Mesh(barrel, barrelMaterial);
    barrelMesh.position.x = 1.2;
    root.add(barrelMesh);

    // Eyepiece lenses
    const lensGroup = new THREE.Group();
    const lens = new THREE.SphereGeometry(0.05, 32, 32);
    const lensMaterial = new THREE.MeshStandardMaterial({ color: 0x333333, roughness: 0.6, metalness: 0 });
    for (let i = 0; i < 6; i++) {
        const angle = Math.radians(i * 30);
        const x = Math.cos(angle) * 0.6;
        const z = Math.sin(angle) * 0.6;
        const pos = new THREE.Vector3(x, 0.02, z);
        const lensMesh = new THREE.Mesh(lens, lensMaterial);
        lensMesh.position.copy(pos);
        lensMesh.rotation.x = Math.PI / 2;
        lensMesh.rotation.y = Math.PI / 4;
        lensMesh.position.y = 0.1;
        lensGroup.add(lensMesh);
    }
    lensGroup.add(barrelMesh);
    root.add(lensGroup);

    // Tripod legs
    const leg = new THREE.LatheGeometry(0.8, 16);
    const legMaterial = new THREE.MeshStandardMaterial({ color: 0x8B4513, roughness: 0.6, metalness: 0.7 });
    const legMesh = new THREE.Mesh(leg, legMaterial);
    legMesh.position.x = -1;
    legMesh.position.y = 0.5;
    legMesh.position.z = 0.5;
    legMesh.rotation.x = 0;
    legMesh.rotation.y = Math.PI / 4;
    legGroup.add(legMesh);
    root.add(legGroup);

    // Brass tube panel
    const panel = new THREE.ConeGeometry(0.6, 8, 16);
    panel.rotation.x = Math.PI / 3;
    panel.position.x = 0.8;
    panel.position.y = 0.4;
    const panelMaterial = new THREE.MeshStandardMaterial({ color: 0xd2b48c, metalness: 0.7, roughness: 0.4 });
    panelMaterial.emissive = new THREE.Color(0xaaaaaa);
    const panelMesh = new THREE.Mesh(panel, panelMaterial);
    panelMesh.position.y = 0.3;
    panelMesh.scale.x = 0.5;
    panelMesh.scale.y = 0.5;
    panelGroup.add(panelMesh);
    root.add(panelGroup);

    // Brass bolts
    const boltGroup = new THREE.Group();
    const bolt = new THREE.CylinderGeometry(0.05, 0.3, 8, 16);
    bolt.rotation.x = Math.PI / 4;
    bolt.position.x = 0;
    bolt.position.z = 0.8;
    boltMaterial = new THREE.MeshStandardMaterial({ color: 0x444444, roughness: 0.6, metalness: 0.7 });
    bolt.scale.x = 0.4;
    bolt.scale.y = 0.4;
    boltMaterial.emissive = new THREE.Color(0x444444);
    for (let i = 0; i < 12; i++) {
        const angle = i * Math.PI / 6;
        const pos = new THREE.Vector3(0, 0, 0.6);
        const offset = new THREE.Vector3(
            Math.cos(angle) * 0.6,
            Math.sin(angle) * 0.6,
            0.05
        );
        boltMaterial.emissive.position.copy(offset);
        boltMaterial.emissive.color.setHSL(0, 1, 0.8);
        bolt.add(new THREE.MeshBasicMaterial({ color: boltMaterial.color }));
        boltGroup.add(bolt);
    }
    boltGroup.position.y = 0.2;
    boltGroup.position.z = 0.8;
    boltGroup.add(bolt);
    root.add(boltGroup);

    // Vents
    const vent = new THREE.ConeGeometry(0.1, 2, 4);
    vent.rotation.x = Math.PI / 2;
    vent.position.x = 0.7;
    vent.position.y = 0.6;
    vent.position.z = 0.3;
    ventMaterial = new THREE.MeshStandardMaterial({ color: 0xffe0e0, roughness: 0.05, metalness: 0 });
    const ventMesh = new THREE.Mesh(vent, ventMaterial);
    ventMaterial.emissive = new THREE.Color(0xffe0e0);
    vent.position.y = -0.3;
    vent.group(boltGroup);
    root.add(ventMesh);

    // Handle
    const handle = new THREE.CylinderGeometry(0.05, 0.6, 0.3, 16);
    handle.rotation.x = Math.PI / 2;
    handle.position.x = 0;
    handle.position.y = 0.8;
    handle.position.z = 0.8;
    handleMaterial = new THREE.MeshStandardMaterial({ color: 0x444444, roughness: 0.95, metalness: 0 });
    handleMaterial.emissive = new THREE.Color(0x444444);
    const handleMesh = new THREE.Mesh(handle, handleMaterial);
    handleMesh.position.y = 0.5;
    handleGroup.add(handleMesh);
    root.add(handleGroup);

    // Glass eyepiece (optional)
    const eyepiece = new THREE.SphereGeometry(0.03, 32, 32);
    eyepiece.color = 0x0000FF;
    eyepiece.emissive = new THREE.Color(0x0000FF);
    eyepiece.scale.set(0.05, 0.05, 0.05);
    const eyepieceMaterial = new THREE.MeshStandardMaterial({ color: eyepiece.color, roughness: 0.05, metalness: 0.05 });
    eyepieceMaterial.emissive = eyepiece;
    eyepiece.position.set(0, 0, -0.1);
    eyepieceGroup = new THREE.Group();
    eyepieceGroup.add(eyepiece);
    eyepieceGroup.position.set(0, 0, -0.1);
    eyepieceGroup.add(eyepieceMesh);
    root.add(eyepieceGroup);

    return root;
}