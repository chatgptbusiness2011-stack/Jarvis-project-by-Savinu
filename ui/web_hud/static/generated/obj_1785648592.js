// 3D Forge model: A realistic 3D model of a sports-style water bottle. Main body is a tall, translucent dark-green plastic cylinder that tapers slightly toward the top. The cap assembly is a rounded rectangular flip-top lid in dark green plastic with black plastic clips or latches on the sides, and a black rubberized grip ring encircling the neck where the cap meets the body. A black fabric carrying strap is attached to the side near the top of the bottle, hanging down along the body. Semi-transparent plastic material with subtle highlights and a matte-finish cap. Realistic proportions and lighting so it looks like a real product render.
// generated 2026-08-02 11:00:29
function buildObject(THREE, scene) {
    const root = new THREE.Group();

    // Materials
    const darkGreenTransMat = new THREE.MeshPhysicalMaterial({
        color: 0x006400,
        transmission: 0.85,
        roughness: 0.05,
        thickness: 0.5,
        transparent: true
    });
    const darkGreenMatteMat = new THREE.MeshPhysicalMaterial({
        color: 0x006400,
        transmission: 0,
        roughness: 0.8,
        metalness: 0
    });
    const blackPlasticMat = new THREE.MeshPhysicalMaterial({
        color: 0x000000,
        transmission: 0,
        roughness: 0.6,
        metalness: 0
    });
    const blackRubberMat = new THREE.MeshPhysicalMaterial({
        color: 0x1a1a1a,
        transmission: 0,
        roughness: 0.95,
        metalness: 0
    });
    const fabricMat = new THREE.MeshStandardMaterial({
        color: 0x222222,
        roughness: 0.9,
        metalness: 0
    });

    // ----- Bottle Body (lathe) -----
    const bodyPoints = [
        new THREE.Vector2(0.50, 0.00),
        new THREE.Vector2(0.48, 0.20),
        new THREE.Vector2(0.45, 0.60),
        new THREE.Vector2(0.42, 1.00),
        new THREE.Vector2(0.40, 1.40),
        new THREE.Vector2(0.38, 1.80),
        new THREE.Vector2(0.35, 2.20),
        new THREE.Vector2(0.33, 2.60),
        new THREE.Vector2(0.30, 3.00)
    ];
    const latheSegments = 32;
    const lathePhiStart = 0;
    const lathePhiLength = Math.PI * 2;

    const bodyGeom = new THREE.LatheGeometry(bodyPoints, latheSegments, lathePhiStart, lathePhiLength);
    const innerPoints = bodyPoints.map(p => new THREE.Vector2(p.x - 0.02, p.y));
    const innerGeom = new THREE.LatheGeometry(innerPoints, latheSegments, lathePhiStart, lathePhiLength);

    const outerBody = new THREE.Mesh(bodyGeom, darkGreenTransMat);
    const innerBody = new THREE.Mesh(innerGeom, darkGreenTransMat);
    outerBody.position.set(0, 0, 0);
    innerBody.position.set(0, 0, 0);

    // Seam ring (thin cylinder)
    const seamGeom = new THREE.CylinderGeometry(0.48, 0.48, 0.02, 24);
    const seamMesh = new THREE.Mesh(seamGeom, darkGreenMatteMat);
    seamMesh.position.set(0, 1.5, 0);

    // Ventilation holes (4)
    const ventGeom = new THREE.CylinderGeometry(0.015, 0.015, 0.02, 12);
    const ventPositions = [
        { angle: 0, y: 2.5 },
        { angle: Math.PI / 2, y: 2.5 },
        { angle: Math.PI, y: 2.5 },
        { angle: 3 * Math.PI / 2, y: 2.5 }
    ];
    const ventMeshes = ventPositions.map(p => {
        const m = new THREE.Mesh(ventGeom, darkGreenMatteMat);
        m.position.set(Math.cos(p.angle) * 0.38, p.y, Math.sin(p.angle) * 0.38);
        m.rotation.z = Math.PI / 2;
        return m;
    });

    // Brand logo (small embossed cylinder)
    const logoGeom = new THREE.CylinderGeometry(0.04, 0.04, 0.005, 16);
    const logoMesh = new THREE.Mesh(logoGeom, darkGreenMatteMat);
    logoMesh.position.set(0, 1.0, 0.30); // front side
    logoMesh.rotation.x = Math.PI / 2;

    // Valve hole detail
    const valveGeom = new THREE.CylinderGeometry(0.02, 0.02, 0.005, 12);
    const valveMesh = new THREE.Mesh(valveGeom, darkGreenMatteMat);
    valveMesh.position.set(0, 2.8, 0.28); // front-upper
    valveMesh.rotation.x = Math.PI / 2;

    const bodyGroup = new THREE.Group();
    bodyGroup.add(outerBody, innerBody, seamMesh, ...ventMeshes, logoMesh, valveMesh);
    root.add(bodyGroup);

    // ----- Cap Assembly -----
    const capHeight = 0.20;
    const capRadius = 0.30; // matches inner top radius approx
    const capGeom = new THREE.CylinderGeometry(capRadius, capRadius, capHeight, 24);
    const capBase = new THREE.Mesh(capGeom, darkGreenMatteMat);
    capBase.position.set(0, 3.0 + capHeight / 2, 0); // bottom at y=3.0

    // Flip-top lid (rounded rectangular approximated by a box)
    const lidWidth = 0.40;
    const lidHeight = 0.08;
    const lidDepth = 0.25;
    const lidGeom = new THREE.BoxGeometry(lidWidth, lidHeight, lidDepth);
    const lidMesh = new THREE.Mesh(lidGeom, darkGreenMatteMat);
    lidMesh.position.set(0, 3.0 + capHeight + lidHeight / 2, 0); // sits on top of cap base

    // Black plastic clips/latches (4)
    const clipGeom = new THREE.BoxGeometry(0.03, 0.02, 0.04);
    const clipPositions = [
        { x: -lidWidth / 2 + 0.05, z: 0 },
        { x: lidWidth / 2 - 0.05, z: 0 },
        { x: 0, z: -lidDepth / 2 + 0.02 },
        { x: 0, z: lidDepth / 2 - 0.02 }
    ];
    const clipMeshes = clipPositions.map(p => {
        const m = new THREE.Mesh(clipGeom, blackPlasticMat);
        m.position.set(p.x, 3.0 + capHeight + lidHeight / 2, p.z);
        return m;
    });

    // Rubberized grip ring (torus)
    const torusGeom = new THREE.TorusGeometry(0.32, 0.015, 12, 48);
    const gripRing = new THREE.Mesh(torusGeom, blackRubberMat);
    gripRing.position.set(0, 2.95, 0); // just below cap base
    gripRing.rotation.x = Math.PI / 2;

    const capGroup = new THREE.Group();
    capGroup.add(capBase, lidMesh, ...clipMeshes, gripRing);
    root.add(capGroup);

    // ----- Strap -----
    const strapWidth = 0.05; // along Z
    const strapThickness = 0.02; // along X
    const strapLength = 0.80; // along Y (vertical)
    const strapGeom = new THREE.BoxGeometry(strapThickness, strapLength, strapWidth);
    const strapMesh = new THREE.Mesh(strapGeom, fabricMat);
    // Attach at side near top: outer surface of bottle at x≈0.45
    strapMesh.position.set(0.45 + strapThickness / 2, 3.0 - strapLength / 2, 0);
    root.add(strapMesh);

    // Stitching details (3 small cylinders along strap)
    const stitchGeom = new THREE.CylinderGeometry(0.003, 0.003, 0.015, 8);
    const stitchYOffsets = [-0.25, 0, 0.25];
    stitchYOffsets.forEach(y => {
        const stitch = new THREE.Mesh(stitchGeom, blackPlasticMat);
        stitch.position.set(strapMesh.position.x, strapMesh.position.y + y, strapMesh.position.z);
        stitch.rotation.z = Math.PI / 2;
        root.add(stitch);
    });

    return root;
}