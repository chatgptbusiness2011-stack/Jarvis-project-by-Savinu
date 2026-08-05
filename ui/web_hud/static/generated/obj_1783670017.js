// 3D Forge model: A realistic, highly detailed 3D model of a professional studio microphone. It features a large-diaphragm condenser mic with a classic grille head (metallic silver mesh), a sleek black or dark grey body, a subtle brand emblem on the front, and a sturdy mount/clip. The grille has an iconic rounded rectangular shape with fine wire mesh texture. The body has smooth metallic gradients. Includes a microphone stand attachment at the base. Lighting should highlight the metallic sheen and mesh details.
// generated 2026-07-10 13:25:05
function buildObject(THREE, scene) {
    const root = new THREE.Group();

    // Grille Head
    const grilleGroup = new THREE.Group();
    const grillePoints = [
        new THREE.Vector2(0, 0),
        new THREE.Vector2(0.3, 0),
        new THREE.Vector2(0.7, 0.3),
        new THREE.Vector2(1, 0.7),
        new THREE.Vector2(1, 1.5),
        new THREE.Vector2(0.7, 1.7),
        new THREE.Vector2(0.3, 1.7),
        new THREE.Vector2(0, 1.5),
        new THREE.Vector2(0, 0.7),
        new THREE.Vector2(0.3, 0.3),
        new THREE.Vector2(0, 0)
    ];
    const grilleGeometry = new THREE.LatheGeometry(grillePoints, 48);
    const grilleMaterial = new THREE.MeshPhysicalMaterial({
        color: 0xc0c0c0,
        metalness: 1,
        roughness: 0.1,
        transmission: 0.9
    });
    const grilleMesh = new THREE.Mesh(grilleGeometry, grilleMaterial);
    grilleMesh.rotation.x = Math.PI / 2;
    grilleMesh.position.y = 1.8;
    grilleGroup.add(grilleMesh);

    // Grille Frame
    const frameGeometry = new THREE.CylinderGeometry(1.05, 1.05, 0.1, 48);
    const frameMaterial = new THREE.MeshPhysicalMaterial({
        color: 0x808080,
        metalness: 0.8,
        roughness: 0.3
    });
    const frameMesh = new THREE.Mesh(frameGeometry, frameMaterial);
    frameMesh.position.y = 1.75;
    grilleGroup.add(frameMesh);

    // Body - Main Capsule
    const bodyGroup = new THREE.Group();
    const bodyGeometry = new THREE.CapsuleGeometry(0.6, 1.5, 32, 16);
    const bodyMaterial = new THREE.MeshPhysicalMaterial({
        color: 0x202020,
        metalness: 0.7,
        roughness: 0.4
    });
    const bodyMesh = new THREE.Mesh(bodyGeometry, bodyMaterial);
    bodyMesh.position.y = 0.5;
    bodyGroup.add(bodyMesh);

    // Body - Upper Segment
    const upperBodyGeometry = new THREE.CapsuleGeometry(0.6, 0.5, 32, 16);
    const upperBodyMaterial = new THREE.MeshPhysicalMaterial({
        color: 0x303030,
        metalness: 0.7,
        roughness: 0.4
    });
    const upperBodyMesh = new THREE.Mesh(upperBodyGeometry, upperBodyMaterial);
    upperBodyMesh.position.y = 1.3;
    bodyGroup.add(upperBodyMesh);

    // Body - Lower Segment
    const lowerBodyGeometry = new THREE.CapsuleGeometry(0.6, 0.5, 32, 16);
    const lowerBodyMaterial = new THREE.MeshPhysicalMaterial({
        color: 0x1a1a1a,
        metalness: 0.7,
        roughness: 0.4
    });
    const lowerBodyMesh = new THREE.Mesh(lowerBodyGeometry, lowerBodyMaterial);
    lowerBodyMesh.position.y = -0.3;
    bodyGroup.add(lowerBodyMesh);

    // Seam Lines
    const seamGeometry = new THREE.CylinderGeometry(0.61, 0.61, 0.02, 32);
    const seamMaterial = new THREE.MeshPhysicalMaterial({
        color: 0x404040,
        metalness: 0.6,
        roughness: 0.5
    });
    for (let i = 0; i < 3; i++) {
        const seamMesh = new THREE.Mesh(seamGeometry, seamMaterial);
        seamMesh.rotation.x = Math.PI / 2;
        seamMesh.position.y = 1.0 - i * 0.5;
        bodyGroup.add(seamMesh);
    }

    // Brand Emblem
    const emblemShape = new THREE.Shape();
    emblemShape.moveTo(0, 0);
    emblemShape.lineTo(0.2, 0);
    emblemShape.lineTo(0.2, 0.1);
    emblemShape.lineTo(0, 0.1);
    emblemShape.lineTo(0, 0);
    const emblemGeometry = new THREE.ExtrudeGeometry(emblemShape, { depth: 0.05 });
    const emblemMaterial = new THREE.MeshPhysicalMaterial({
        color: 0x0000ff,
        metalness: 0.5,
        roughness: 0.3
    });
    const emblemMesh = new THREE.Mesh(emblemGeometry, emblemMaterial);
    emblemMesh.position.set(0, 1.4, 0.61);
    bodyGroup.add(emblemMesh);

    // Mount/Clip
    const mountGroup = new THREE.Group();
    const clipGeometry = new THREE.BoxGeometry(0.3, 0.2, 0.1);
    const clipMaterial = new THREE.MeshPhysicalMaterial({
        color: 0x303030,
        metalness: 0.6,
        roughness: 0.5
    });
    const clipMesh = new THREE.Mesh(clipGeometry, clipMaterial);
    clipMesh.position.y = 0.3;
    mountGroup.add(clipMesh);

    // Mount Bolts
    const boltGeometry = new THREE.CylinderGeometry(0.03, 0.03, 0.1, 16);
    const boltMaterial = new THREE.MeshPhysicalMaterial({
        color: 0x808080,
        metalness: 0.8,
        roughness: 0.3
    });
    for (let i = 0; i < 4; i++) {
        const boltMesh = new THREE.Mesh(boltGeometry, boltMaterial);
        boltMesh.rotation.x = Math.PI / 2;
        boltMesh.position.set(
            0.15 * (i % 2 === 0 ? 1 : -1),
            0.25 + (i >= 2 ? 0.1 : 0),
            0.05
        );
        mountGroup.add(boltMesh);
    }

    // Stand Attachment
    const standGroup = new THREE.Group();
    const standBaseGeometry = new THREE.CylinderGeometry(0.2, 0.2, 0.3, 32);
    const standBaseMaterial = new THREE.MeshPhysicalMaterial({
        color: 0x404040,
        metalness: 0.7,
        roughness: 0.4
    });
    const standBaseMesh = new THREE.Mesh(standBaseGeometry, standBaseMaterial);
    standBaseMesh.position.y = -0.6;
    standGroup.add(standBaseMesh);

    // Stand Tube
    const standTubeGeometry = new THREE.CylinderGeometry(0.05, 0.05, 1.5, 16);
    const standTubeMaterial = new THREE.MeshPhysicalMaterial({
        color: 0x808080,
        metalness: 0.8,
        roughness: 0.2
    });
    const standTubeMesh = new THREE.Mesh(standTubeGeometry, standTubeMaterial);
    standTubeMesh.position.y = -1.45;
    standGroup.add(standTubeMesh);

    // Stand Base
    const standFootGeometry = new THREE.CylinderGeometry(0.3, 0.3, 0.1, 32);
    const standFootMaterial = new THREE.MeshPhysicalMaterial({
        color: 0x202020,
        metalness: 0.6,
        roughness: 0.5
    });
    const standFootMesh = new THREE.Mesh(standFootGeometry, standFootMaterial);
    standFootMesh.position.y = -2.2;
    standGroup.add(standFootMesh);

    // Vents
    const ventGeometry = new THREE.RingGeometry(0.55, 0.6, 16);
    const ventMaterial = new THREE.MeshPhysicalMaterial({
        color: 0x1a1a1a,
        metalness: 0.5,
        roughness: 0.6
    });
    for (let i = 0; i < 2; i++) {
        const ventMesh = new THREE.Mesh(ventGeometry, ventMaterial);
        ventMesh.rotation.x = Math.PI / 2;
        ventMesh.position.y = 0.8 + i * 0.5;
        bodyGroup.add(ventMesh);
    }

    // Trim Details
    const trimGeometry = new THREE.TorusGeometry(0.6, 0.02, 16, 32);
    const trimMaterial = new THREE.MeshPhysicalMaterial({
        color: 0x808080,
        metalness: 0.7,
        roughness: 0.3
    });
    const trimMesh = new THREE.Mesh(trimGeometry, trimMaterial);
    trimMesh.position.y = 1.6;
    grilleGroup.add(trimMesh);

    // Assemble Groups
    root.add(grilleGroup);
    root.add(bodyGroup);
    root.add(mountGroup);
    root.add(standGroup);

    return root;
}