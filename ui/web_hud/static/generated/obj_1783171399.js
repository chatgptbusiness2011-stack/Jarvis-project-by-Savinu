// 3D Forge model: A detailed Japanese katana with a curved, single-edged blade, a square tsuba (guard), wrapped tsuka (handle) with diamond-pattern ray skin and black cord wrap, a polished steel blade with hamon line, and a small kashira (pommel). The katana has a traditional saya (scabbard) with a black lacquered finish. The blade is forged with a visible temper line and a slight curve.
// generated 2026-07-04 18:54:39
function buildObject(THREE, scene) {
    const root = new THREE.Group();

    // Materials
    const bladeMaterial = new THREE.MeshStandardMaterial({ color: 0x888888, metalness: 0.8, roughness: 0.3 });
    const hamonMaterial = new THREE.MeshStandardMaterial({ color: 0xcccccc, metalness: 0.7, roughness: 0.2 });
    const temperMaterial = new THREE.MeshStandardMaterial({ color: 0x555555, metalness: 0.7, roughness: 0.3 });
    const tsubaMaterial = new THREE.MeshStandardMaterial({ color: 0x666666, metalness: 0.7, roughness: 0.4 });
    const boltMaterial = new THREE.MeshStandardMaterial({ color: 0x444444, metalness: 0.7, roughness: 0.4 });
    const handleWoodMaterial = new THREE.MeshStandardMaterial({ color: 0x3a2e1b, metalness: 0.0, roughness: 0.6 });
    const diamondWrapMaterial = new THREE.MeshStandardMaterial({ color: 0x555555, metalness: 0.0, roughness: 0.8 });
    const cordMaterial = new THREE.MeshStandardMaterial({ color: 0x000000, metalness: 0.0, roughness: 0.9 });
    const pommelMaterial = new THREE.MeshStandardMaterial({ color: 0x888888, metalness: 0.8, roughness: 0.3 });
    const sayaMaterial = new THREE.MeshStandardMaterial({ color: 0x000000, metalness: 0.0, roughness: 0.8 });

    // Blade geometry
    const bladeProfilePoints = [
        new THREE.Vector2(0, 0),
        new THREE.Vector2(0.02, 0.05),
        new THREE.Vector2(0.04, 0.15),
        new THREE.Vector2(0.06, 0.3),
        new THREE.Vector2(0.07, 0.5),
        new THREE.Vector2(0.06, 0.7),
        new THREE.Vector2(0.04, 0.9),
        new THREE.Vector2(0.02, 1.0),
        new THREE.Vector2(0, 1.1)
    ];
    const bladeLatheGeom = new THREE.LatheGeometry(bladeProfilePoints, 32, 0, Math.PI);
    const bladeMesh = new THREE.Mesh(bladeLatheGeom, bladeMaterial);
    bladeMesh.rotation.x = -10 * Math.PI / 180;
    bladeMesh.position.set(0, 0, 0);
    root.add(bladeMesh);

    // Hamon line
    const hamonGeom = new THREE.CylinderGeometry(0.001, 0.001, 1.2, 8);
    const hamonMesh = new THREE.Mesh(hamonGeom, hamonMaterial);
    hamonMesh.rotation.x = -10 * Math.PI / 180;
    hamonMesh.position.set(0, 0.55, 0);
    root.add(hamonMesh);

    // Temper line
    const temperGeom = new THREE.CylinderGeometry(0.0008, 0.0008, 1.2, 8);
    const temperMesh = new THREE.Mesh(temperGeom, temperMaterial);
    temperMesh.rotation.x = -10 * Math.PI / 180;
    temperMesh.position.set(0, 0.55, 0);
    root.add(temperMesh);

    // Tsuba (guard)
    const tsubaGeom = new THREE.BoxGeometry(0.15, 0.15, 0.02);
    const tsubaMesh = new THREE.Mesh(tsubaGeom, tsubaMaterial);
    tsubaMesh.position.set(0, 1.2, 0);
    root.add(tsubaMesh);

    // Tsuba bolts
    const boltGeom = new THREE.CylinderGeometry(0.01, 0.01, 0.02, 12);
    const boltPositions = [
        [-0.07, -0.07, 0],
        [0.07, -0.07, 0],
        [-0.07, 0.07, 0],
        [0.07, 0.07, 0]
    ];
    for (let i = 0; i < boltPositions.length; i++) {
        const boltMesh = new THREE.Mesh(boltGeom, boltMaterial);
        boltMesh.rotation.x = Math.PI / 2;
        boltMesh.position.set(boltPositions[i][0], boltPositions[i][1], boltPositions[i][2]);
        tsubaMesh.add(boltMesh);
    }

    // Handle core
    const handleCoreGeom = new THREE.CylinderGeometry(0.04, 0.04, 1.0, 32);
    const handleCoreMesh = new THREE.Mesh(handleCoreGeom, handleWoodMaterial);
    handleCoreMesh.position.set(0, -0.6, 0);
    root.add(handleCoreMesh);

    // Handle wrap rings (diamond pattern approximation)
    const ringGeom = new THREE.CylinderGeometry(0.045, 0.045, 0.02, 32);
    for (let i = 0; i < 10; i++) {
        const ringMesh = new THREE.Mesh(ringGeom, diamondWrapMaterial);
        ringMesh.position.set(0, -0.6 + i * 0.1, 0);
        handleCoreMesh.add(ringMesh);
    }

    // Black cord wrap
    const cordGeom = new THREE.CylinderGeometry(0.04, 0.04, 0.02, 32);
    for (let i = 0; i < 10; i++) {
        const cordMesh = new THREE.Mesh(cordGeom, cordMaterial);
        cordMesh.position.set(0, -0.6 + i * 0.1, 0);
        handleCoreMesh.add(cordMesh);
    }

    // Pommel
    const pommelGeom = new THREE.SphereGeometry(0.05, 32, 32);
    const pommelMesh = new THREE.Mesh(pommelGeom, pommelMaterial);
    pommelMesh.position.set(0, -1.1, 0);
    handleCoreMesh.add(pommelMesh);

    // Handle seam
    const seamGeom = new THREE.CylinderGeometry(0.005, 0.005, 0.02, 12);
    const seamMesh = new THREE.Mesh(seamGeom, boltMaterial);
    seamMesh.position.set(0, -0.6, 0);
    handleCoreMesh.add(seamMesh);

    // Saya (scabbard)
    const scabbardGeom = new THREE.BoxGeometry(0.2, 1.3, 0.06);
    const scabbardMesh = new THREE.Mesh(scabbardGeom, sayaMaterial);
    scabbardMesh.position.set(0, -0.65, 0);
    root.add(scabbardMesh);

    // Scabbard inner
    const scabbardInnerGeom = new THREE.BoxGeometry(0.19, 1.2, 0.05);
    const scabbardInnerMesh = new THREE.Mesh(scabbardInnerGeom, sayaMaterial);
    scabbardInnerMesh.position.set(0, -0.65, 0);
    scabbardMesh.add(scabbardInnerMesh);

    // Scabbard seam
    const scabbardSeamGeom = new THREE.CylinderGeometry(0.01, 0.01, 0.06, 12);
    const scabbardSeamMesh = new THREE.Mesh(scabbardSeamGeom, boltMaterial);
    scabbardSeamMesh.rotation.x = Math.PI / 2;
    scabbardSeamMesh.position.set(0, -0.65, 0);
    scabbardMesh.add(scabbardSeamMesh);

    // Scabbard handle
    const scabbardHandleGeom = new THREE.CylinderGeometry(0.02, 0.02, 0.1, 32);
    const scabbardHandleMesh = new THREE.Mesh(scabbardHandleGeom, boltMaterial);
    scabbardHandleMesh.position.set(0, -0.9, 0);
    scabbardMesh.add(scabbardHandleMesh);

    return root;
}