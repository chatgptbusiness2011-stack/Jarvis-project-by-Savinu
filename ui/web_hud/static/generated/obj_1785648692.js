// 3D Forge model: A super realistic 3D model of a modern designer lounge chair. Curved molded plywood shell in warm walnut wood with visible wood grain texture, upholstered seat cushion in smooth dark brown leather, and slim brushed-metal legs with black rubber feet. Soft studio lighting, subtle shadows, realistic material reflections on the leather and metal, photorealistic product-render quality so it looks like a real high-end furniture photograph.
// generated 2026-08-02 11:03:11
function buildObject(THREE, scene) {
    const root = new THREE.Group();

    // ============================================
    // MATERIALS
    // ============================================
    const walnutMaterial = new THREE.MeshPhysicalMaterial({
        color: 0x5D3A1A,
        metalness: 0.0,
        roughness: 0.45,
        clearcoat: 0.3,
        clearcoatRoughness: 0.25,
        sheen: 0.15,
        sheenColor: 0x3D2514,
        envMapIntensity: 1.0
    });

    const walnutEdgeMaterial = new THREE.MeshPhysicalMaterial({
        color: 0x4A2F14,
        metalness: 0.0,
        roughness: 0.55,
        clearcoat: 0.2,
        clearcoatRoughness: 0.35
    });

    const leatherMaterial = new THREE.MeshPhysicalMaterial({
        color: 0x1C140C,
        metalness: 0.0,
        roughness: 0.65,
        clearcoat: 0.15,
        clearcoatRoughness: 0.4,
        sheen: 0.25,
        sheenColor: 0x2A1F14,
        envMapIntensity: 0.9
    });

    const leatherStitchMaterial = new THREE.MeshPhysicalMaterial({
        color: 0x140D08,
        metalness: 0.0,
        roughness: 0.85
    });

    const brushedMetalMaterial = new THREE.MeshPhysicalMaterial({
        color: 0xB8B8C0,
        metalness: 0.85,
        roughness: 0.35,
        clearcoat: 0.1,
        clearcoatRoughness: 0.2,
        envMapIntensity: 1.2
    });

    const brushedMetalDarkMaterial = new THREE.MeshPhysicalMaterial({
        color: 0x8A8A95,
        metalness: 0.9,
        roughness: 0.28,
        clearcoat: 0.15,
        clearcoatRoughness: 0.15,
        envMapIntensity: 1.3
    });

    const rubberFootMaterial = new THREE.MeshPhysicalMaterial({
        color: 0x121212,
        metalness: 0.0,
        roughness: 0.95
    });

    const boltMaterial = new THREE.MeshPhysicalMaterial({
        color: 0x6E6E78,
        metalness: 0.95,
        roughness: 0.15,
        envMapIntensity: 1.4
    });

    const plyLayerMaterial = new THREE.MeshPhysicalMaterial({
        color: 0x3D2814,
        metalness: 0.0,
        roughness: 0.6
    });

    // ============================================
    // GEOMETRIES (reused)
    // ============================================
    const boltGeom = new THREE.CylinderGeometry(0.012, 0.012, 0.018, 12);
    const boltHeadGeom = new THREE.CylinderGeometry(0.02, 0.02, 0.006, 12);
    const rubberFootGeom = new THREE.CylinderGeometry(0.028, 0.03, 0.015, 16);
    const legTubeGeom = new THREE.CylinderGeometry(0.018, 0.018, 1, 16, 1, true);
    const legTubeShortGeom = new THREE.CylinderGeometry(0.018, 0.018, 0.45, 16, 1, true);
    const bracketGeom = new THREE.BoxGeometry(0.08, 0.012, 0.08);
    const stitchGeom = new THREE.CapsuleGeometry(0.0035, 0.012, 4, 8);
    const plyLayerGeom = new THREE.BoxGeometry(0.55, 0.003, 0.48);

    // ============================================
    // PLYWOOD SHELL - Main curved form using LatheGeometry
    // ============================================
    const shellProfile = [
        new THREE.Vector2(0.0, 0.0),
        new THREE.Vector2(0.0, 0.08),
        new THREE.Vector2(0.06, 0.12),
        new THREE.Vector2(0.11, 0.16),
        new THREE.Vector2(0.16, 0.20),
        new THREE.Vector2(0.21, 0.24),
        new THREE.Vector2(0.25, 0.28),
        new THREE.Vector2(0.28, 0.32),
        new THREE.Vector2(0.30, 0.36),
        new THREE.Vector2(0.31, 0.40),
        new THREE.Vector2(0.315, 0.44),
        new THREE.Vector2(0.31, 0.48),
        new THREE.Vector2(0.30, 0.52),
        new THREE.Vector2(0.28, 0.56),
        new THREE.Vector2(0.25, 0.60),
        new THREE.Vector2(0.21, 0.64),
        new THREE.Vector2(0.16, 0.68),
        new THREE.Vector2(0.11, 0.72),
        new THREE.Vector2(0.06, 0.76),
        new THREE.Vector2(0.0, 0.80)
    ];

    const shellGeom = new THREE.LatheGeometry(shellProfile, 48);
    shellGeom.scale(1.0, 1.0, 0.55);
    shellGeom.rotateX(-Math.PI / 2);
    shellGeom.translate(0, 0.08, 0);

    const shell = new THREE.Mesh(shellGeom, walnutMaterial);
    shell.castShadow = true;
    shell.receiveShadow = true;
    root.add(shell);

    // Shell inner surface (slightly offset, darker)
    const innerShellGeom = shellGeom.clone();
    innerShellGeom.scale(0.97, 0.97, 0.97);
    const innerShell = new THREE.Mesh(innerShellGeom, new THREE.MeshPhysicalMaterial({
        color: 0x3A2512,
        metalness: 0.0,
        roughness: 0.55,
        clearcoat: 0.1,
        clearcoatRoughness: 0.4
    }));
    innerShell.position.y = 0.005;
    root.add(innerShell);

    // ============================================
    // EXPOSED PLY LAYERS - Edge detail along perimeter
    // ============================================
    const plyEdgeGroup = new THREE.Group();
    for (let i = 0; i < 12; i++) {
        const layer = new THREE.Mesh(plyLayerGeom, plyLayerMaterial);
        layer.position.y = 0.08 + i * 0.006;
        layer.rotation.x = -Math.PI / 2;
        // Taper the layers to follow shell curve
        const scale = 1.0 - (i * 0.02);
        layer.scale.set(scale, 1.0, scale);
        plyEdgeGroup.add(layer);
    }
    plyEdgeGroup.position.set(0, 0, -0.24);
    root.add(plyEdgeGroup);

    // Second ply edge (front curve)
    const plyEdgeGroup2 = new THREE.Group();
    for (let i = 0; i < 12; i++) {
        const layer = new THREE.Mesh(plyLayerGeom, plyLayerMaterial);
        layer.position.y = 0.08 + i * 0.006;
        layer.rotation.x = -Math.PI / 2;
        const scale = 0.85 - (i * 0.015);
        layer.scale.set(scale, 1.0, scale);
        plyEdgeGroup2.add(layer);
    }
    plyEdgeGroup2.position.set(0, 0, 0.22);
    plyEdgeGroup2.rotation.x = Math.PI / 6;
    root.add(plyEdgeGroup2);

    // ============================================
    // SEAT CUSHION (Leather)
    // ============================================
    const seatCushionGeom = new THREE.CapsuleGeometry(0.26, 0.12, 16, 24);
    const seatCushion = new THREE.Mesh(seatCushionGeom, leatherMaterial);
    seatCushion.position.set(0, 0.38, -0.02);
    seatCushion.rotation.x = -0.15;
    seatCushion.scale.set(1.0, 0.65, 0.9);
    seatCushion.castShadow = true;
    seatCushion.receiveShadow = true;
    root.add(seatCushion);

    // Seat cushion top tufting detail
    const tuftGeom = new THREE.CylinderGeometry(0.018, 0.022, 0.012, 12);
    const tuftPositions = [
        [-0.12, 0.42, -0.05], [0.12, 0.42, -0.05],
        [-0.12, 0.42, 0.08], [0.12, 0.42, 0.08],
        [0.0, 0.43, 0.015]
    ];
    tuftPositions.forEach(pos => {
        const tuft = new THREE.Mesh(tuftGeom, leatherMaterial);
        tuft.position.set(...pos);
        tuft.rotation.x = -0.15;
        root.add(tuft);
    });

    // ============================================
    // BACK CUSHION (Leather)
    // ============================================
    const backCushionGeom = new THREE.CapsuleGeometry(0.24, 0.18, 16, 24);
    const backCushion = new THREE.Mesh(backCushionGeom, leatherMaterial);
    backCushion.position.set(0, 0.62, -0.18);
    backCushion.rotation.x = 0.25;
    backCushion.scale.set(1.0, 0.75, 0.6);
    backCushion.castShadow = true;
    backCushion.receiveShadow = true;
    root.add(backCushion);

    // Back cushion tufts
    const backTuftPositions = [
        [-0.1, 0.68, -0.2], [0.1, 0.68, -0.2],
        [-0.1, 0.55, -0.2], [0.1, 0.55, -0.2]
    ];
    backTuftPositions.forEach(pos => {
        const tuft = new THREE.Mesh(tuftGeom, leatherMaterial);
        tuft.position.set(...pos);
        tuft.rotation.x = 0.25;
        root.add(tuft);
    });

    // ============================================
    // HEADREST CUSHION (Leather)
    // ============================================
    const headrestGeom = new THREE.CapsuleGeometry(0.18, 0.08, 12, 16);
    const headrest = new THREE.Mesh(headrestGeom, leatherMaterial);
    headrest.position.set(0, 0.88, -0.22);
    headrest.rotation.x = 0.35;
    headrest.scale.set(1.0, 0.6, 0.5);
    headrest.castShadow = true;
    root.add(headrest);

    // ============================================
    // LEATHER STITCHING DETAILS
    // ============================================
    const stitchGroup = new THREE.Group();
    // Seat perimeter stitch
    for (let i = 0; i < 32; i++) {
        const angle = (i / 32) * Math.PI * 2;
        const stitch = new THREE.Mesh(stitchGeom, leatherStitchMaterial);
        stitch.position.set(
            Math.cos(angle) * 0.25,
            0.38 + Math.sin(angle) * 0.02,
            -0.02 + Math.sin(angle) * 0.08
        );
        stitch.rotation.z = angle;
        stitch.rotation.x = -0.15;
        stitchGroup.add(stitch);
    }
    // Back cushion perimeter stitch
    for (let i = 0; i < 24; i++) {
        const angle = (i / 24) * Math.PI * 2;
        const stitch = new THREE.Mesh(stitchGeom, leatherStitchMaterial);
        stitch.position.set(
            Math.cos(angle) * 0.22,
            0.62 + Math.sin(angle) * 0.03,
            -0.18
        );
        stitch.rotation.z = angle + Math.PI / 2;
        stitch.rotation.x = 0.25;
        stitchGroup.add(stitch);
    }
    root.add(stitchGroup);

    // ============================================
    // METAL LEG FRAME - Base structure
    // ============================================
    const legFrame = new THREE.Group();

    // Front legs (splayed outward)
    const frontLegPositions = [
        [-0.22, 0, 0.18],
        [0.22, 0, 0.18]
    ];

    frontLegPositions.forEach((pos, idx) => {
        const legGroup = new THREE.Group();

        // Main leg tube
        const leg = new THREE.Mesh(legTubeGeom, brushedMetalMaterial);
        leg.position.set(pos[0], 0.4, pos[2]);
        leg.rotation.z = idx === 0 ? -0.12 : 0.12;
        leg.rotation.x = -0.08;
        leg.scale.y = 0.42;
        leg.castShadow = true;
        legGroup.add(leg);

        // Upper leg segment (connects to shell)
        const upperLeg = new THREE.Mesh(legTubeShortGeom, brushedMetalDarkMaterial);
        upperLeg.position.set(pos[0], 0.62, pos[2] - 0.05);
        upperLeg.rotation.z = idx === 0 ? -0.12 : 0.12;
        upperLeg.rotation.x = -0.08;
        upperLeg.scale.y = 0.5;
        legGroup.add(upperLeg);

        // Bracket at top
        const bracket = new THREE.Mesh(bracketGeom, brushedMetalDarkMaterial);
        bracket.position.set(pos[0], 0.78, pos[2] - 0.08);
        bracket.rotation.z = idx === 0 ? -0.12 : 0.12;
        bracket.rotation.x = -0.08;
        legGroup.add(bracket);

        // Bolts on bracket (4 per bracket)
        for (let bx = -1; bx <= 1; bx += 2) {
            for (let bz = -1; bz <= 1; bz += 2) {
                const bolt = new THREE.Mesh(boltGeom, boltMaterial);
                bolt.position.set(
                    pos[0] + bx * 0.025,
                    0.78,
                    pos[2] - 0.08 + bz * 0.025
                );
                bolt.rotation.x = Math.PI / 2;
                legGroup.add(bolt);

                const boltHead = new THREE.Mesh(boltHeadGeom, boltMaterial);
                boltHead.position.copy(bolt.position);
                boltHead.position.y += 0.012;
                boltHead.rotation.x = Math.PI / 2;
                legGroup.add(boltHead);
            }
        }

        // Rubber foot
        const foot = new THREE.Mesh(rubberFootGeom, rubberFootMaterial);
        foot.position.set(pos[0], 0.015, pos[2]);
        foot.rotation.z = idx === 0 ? -0.12 : 0.12;
        foot.rotation.x = -0.08;
        legGroup.add(foot);

        legFrame.add(legGroup);
    });

    // Rear legs (splayed backward)
    const rearLegPositions = [
        [-0.2, 0, -0.22],
        [0.2, 0, -0.22]
    ];

    rearLegPositions.forEach((pos, idx) => {
        const legGroup = new THREE.Group();

        const leg = new THREE.Mesh(legTubeGeom, brushedMetalMaterial);
        leg.position.set(pos[0], 0.4, pos[2]);
        leg.rotation.z = idx === 0 ? -0.1 : 0.1;
        leg.rotation.x = 0.12;
        leg.scale.y = 0.42;
        leg.castShadow = true;
        legGroup.add(leg);

        const upperLeg = new THREE.Mesh(legTubeShortGeom, brushedMetalDarkMaterial);
        upperLeg.position.set(pos[0], 0.62, pos[2] + 0.05);
        upperLeg.rotation.z = idx === 0 ? -0.1 : 0.1;
        upperLeg.rotation.x = 0.12;
        upperLeg.scale.y = 0.5;
        legGroup.add(upperLeg);

        const bracket = new THREE.Mesh(bracketGeom, brushedMetalDarkMaterial);
        bracket.position.set(pos[0], 0.78, pos[2] + 0.08);
        bracket.rotation.z = idx === 0 ? -0.1 : 0.1;
        bracket.rotation.x = 0.12;
        legGroup.add(bracket);

        for (let bx = -1; bx <= 1; bx += 2) {
            for (let bz = -1; bz <= 1; bz += 2) {
                const bolt = new THREE.Mesh(boltGeom, boltMaterial);
                bolt.position.set(
                    pos[0] + bx * 0.025,
                    0.78,
                    pos[2] + 0.08 + bz * 0.025
                );
                bolt.rotation.x = -Math.PI / 2;
                legGroup.add(bolt);

                const boltHead = new THREE.Mesh(boltHeadGeom, boltMaterial);
                boltHead.position.copy(bolt.position);
                boltHead.position.y += 0.012;
                boltHead.rotation.x = -Math.PI / 2;
                legGroup.add(boltHead);
            }
        }

        const foot = new THREE.Mesh(rubberFootGeom, rubberFootMaterial);
        foot.position.set(pos[0], 0.015, pos[2]);
        foot.rotation.z = idx === 0 ? -0.1 : 0.1;
        foot.rotation.x = 0.12;
        legGroup.add(foot);

        legFrame.add(legGroup);
    });

    // Cross brace (front)
    const frontBraceGeom = new THREE.CylinderGeometry(0.014, 0.014, 0.48, 12, 1, true);
    const frontBrace = new THREE.Mesh(frontBraceGeom, brushedMetalMaterial);
    frontBrace.position.set(0, 0.15, 0.18);
    frontBrace.rotation.z = Math.PI / 2;
    frontBrace.castShadow = true;
    legFrame.add(frontBrace);

    // Cross brace (rear)
    const rearBrace = new THREE.Mesh(frontBraceGeom, brushedMetalMaterial);
    rearBrace.position.set(0, 0.15, -0.22);
    rearBrace.rotation.z = Math.PI / 2;
    rearBrace.castShadow = true;
    legFrame.add(rearBrace);

    // Side braces
    const sideBraceGeom = new THREE.CylinderGeometry(0.012, 0.012, 0.42, 10, 1, true);
    [-1, 1].forEach(side => {
        const brace = new THREE.Mesh(sideBraceGeom, brushedMetalMaterial);
        brace.position.set(side * 0.21, 0.15, -0.02);
        brace.rotation.x = Math.PI / 2;
        brace.castShadow = true;
        legFrame.add(brace);
    });

    root.add(legFrame);

    // ============================================
    // SHELL-TO-FRAME CONNECTION PLATES
    // ============================================
    const plateGeom = new THREE.BoxGeometry(0.06, 0.01, 0.06);
    const platePositions = [
        [-0.22, 0.78, -0.08],
        [0.22, 0.78, -0.08],
        [-0.2, 0.78, 0.08],
        [0.2, 0.78, 0.08]
    ];

    platePositions.forEach(pos => {
        const plate = new THREE.Mesh(plateGeom, brushedMetalDarkMaterial);
        plate.position.set(...pos);
        plate.castShadow = true;
        root.add(plate);

        // Bolts on plate
        for (let bx = -1; bx <= 1; bx += 2) {
            for (let bz = -1; bz <= 1; bz += 2) {
                const bolt = new THREE.Mesh(boltGeom, boltMaterial);
                bolt.position.set(pos[0] + bx * 0.015, pos[1] - 0.005, pos[2] + bz * 0.015);
                bolt.rotation.x = Math.PI / 2;
                root.add(bolt);

                const boltHead = new THREE.Mesh(boltHeadGeom, boltMaterial);
                boltHead.position.copy(bolt.position);
                boltHead.position.y -= 0.012;
                boltHead.rotation.x = Math.PI / 2;
                root.add(boltHead);
            }
        }
    });

    // ============================================
    // ADDITIONAL DETAIL: SHELL EDGE TRIM (thin metal accent)
    // ============================================
    const trimGeom = new THREE.TorusGeometry(0.28, 0.004, 8, 64, Math.PI * 1.8);
    const frontTrim = new THREE.Mesh(trimGeom, new THREE.MeshPhysicalMaterial({
        color: 0xC8C8D0,
        metalness: 0.9,
        roughness: 0.2,
        clearcoat: 0.3,
        clearcoatRoughness: 0.1,
        envMapIntensity: 1.5
    }));
    frontTrim.position.set(0, 0.36, 0.22);
    frontTrim.rotation.x = Math.PI / 2;
    root.add(frontTrim);

    const backTrim = new THREE.Mesh(trimGeom, frontTrim.material);
    backTrim.position.set(0, 0.58, -0.24);
    backTrim.rotation.x = Math.PI / 2;
    backTrim.rotation.z = Math.PI;
    root.add(backTrim);

    // ============================================
    // SUBTLE WOOD GRAIN SIMULATION - Fine geometry lines on shell
    // ============================================
    const grainGroup = new THREE.Group();
    const grainLineGeom = new THREE.BoxGeometry(0.48, 0.0008, 0.0015);
    for (let i = 0; i < 18; i++) {
        const line = new THREE.Mesh(grainLineGeom, new THREE.MeshPhysicalMaterial({
            color: 0x35200F,
            metalness: 0.0,
            roughness: 0.7,
            transparent: true,
            opacity: 0.4
        }));
        line.position.set(
            (Math.random() - 0.5) * 0.1,
            0.12 + i * 0.035,
            (Math.random() - 0.5) * 0.05
        );
        line.rotation.z = (Math.random() - 0.5) * 0.3;
        grainGroup.add(line);
    }
    for (let i = 0; i < 12; i++) {
        const line = new THREE.Mesh(grainLineGeom, grainGroup.children[0].material);
        line.position.set(
            (Math.random() - 0.5) * 0.1,
            0.55 + i * 0.02,
            -0.15 + (Math.random() - 0.5) * 0.08
        );
        line.rotation.z = (Math.random() - 0.5) * 0.4;
        grainGroup.add(line);
    }
    root.add(grainGroup);

    // ============================================
    // FINAL POSITIONING - Center the chair
    // ============================================
    root.position.y = -0.02;

    return root;
}