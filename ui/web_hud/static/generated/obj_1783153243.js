// 3D Forge model: A hypercar with a prominent rear spoiler, sleek aerodynamic body, low profile, aggressive front splitter, side air intakes, carbon fiber accents, wide rear diffuser, center-exit exhaust, and a massive adjustable rear wing/spoiler. Futuristic design with sharp angular lines, matte metallic paint with glossy carbon fiber details, exposed mechanical elements visible through rear window.
// generated 2026-07-04 13:52:30
function buildObject(THREE, scene) {
    const root = new THREE.Group();

    // Materials
    const paintMat = new THREE.MeshPhysicalMaterial({ color: 0x222222, metalness: 0.7, roughness: 0.4, clearcoat: 0.2, clearcoatRoughness: 0.1 });
    const carbonMat = new THREE.MeshStandardMaterial({ color: 0x111111, metalness: 0.9, roughness: 0.3 });
    const chromeMat = new THREE.MeshStandardMaterial({ color: 0xffffff, metalness: 1, roughness: 0.1 });
    const glassMat = new THREE.MeshPhysicalMaterial({ color: 0x000000, transmission: 0.9, roughness: 0.05, metalness: 0, transparent: true });
    const rubberMat = new THREE.MeshStandardMaterial({ color: 0x1a1a1a, metalness: 0, roughness: 0.95 });
    const exhaustMat = new THREE.MeshStandardMaterial({ color: 0x555555, metalness: 0.8, roughness: 0.2 });
    const interiorMat = new THREE.MeshStandardMaterial({ color: 0x333333, metalness: 0.6, roughness: 0.5 });

    // Helper function for bolts
    function createBolt(radius, height) {
        const geo = new THREE.CylinderGeometry(radius, radius, height, 12);
        const mesh = new THREE.Mesh(geo, chromeMat);
        mesh.rotation.x = Math.PI / 2;
        return mesh;
    }

    // Main chassis - low profile body
    const bodyShape = new THREE.Shape();
    bodyShape.moveTo(-1.2, 0);
    bodyShape.lineTo(-1.2, 0.2);
    bodyShape.quadraticCurveTo(-1.2, 0.4, -1.0, 0.5);
    bodyShape.lineTo(1.0, 0.5);
    bodyShape.quadraticCurveTo(1.2, 0.4, 1.2, 0.2);
    bodyShape.lineTo(1.2, 0);
    bodyShape.quadraticCurveTo(1.2, -0.2, 1.0, -0.3);
    bodyShape.lineTo(-1.0, -0.3);
    bodyShape.quadraticCurveTo(-1.2, -0.2, -1.2, 0);
    const extrudeSettings = { depth: 4.0, bevelEnabled: false };
    const bodyGeo = new THREE.ExtrudeGeometry(bodyShape, extrudeSettings);
    const bodyMesh = new THREE.Mesh(bodyGeo, paintMat);
    bodyMesh.position.set(-2, -0.5, -2);
    root.add(bodyMesh);

    // Front splitter
    const splitterGeo = new THREE.BoxGeometry(4.2, 0.1, 0.3);
    const splitter = new THREE.Mesh(splitterGeo, carbonMat);
    splitter.position.set(0, -0.55, 2.15);
    root.add(splitter);

    // Side air intakes (left/right)
    for (let i = 0; i < 2; i++) {
        const intakeGeo = new THREE.BoxGeometry(0.8, 0.4, 0.2);
        const intake = new THREE.Mesh(intakeGeo, carbonMat);
        intake.position.set(i === 0 ? -1.5 : 1.5, -0.2, 0.8);
        intake.rotation.y = (i === 0 ? 1 : -1) * Math.PI / 12;
        root.add(intake);
        // bolts on intake
        for (let bx = -0.3; bx <= 0.3; bx += 0.6) {
            const bolt = createBolt(0.02, 0.08);
            bolt.position.set(intake.position.x + bx, intake.position.y + 0.2, intake.position.z);
            root.add(bolt);
        }
    }

    // Wheels (4)
    const wheelGeo = new THREE.TorusGeometry(0.45, 0.15, 16, 100);
    const rimGeo = new THREE.CylinderGeometry(0.12, 0.12, 0.3, 32);
    const wheelPositions = [
        [-1.2, -0.6, 1.5],
        [1.2, -0.6, 1.5],
        [-1.2, -0.6, -1.5],
        [1.2, -0.6, -1.5]
    ];
    wheelPositions.forEach(pos => {
        const wheel = new THREE.Mesh(wheelGeo, carbonMat);
        wheel.position.set(pos[0], pos[1], pos[2]);
        wheel.rotation.x = Math.PI / 2;
        root.add(wheel);

        const rim = new THREE.Mesh(rimGeo, chromeMat);
        rim.position.set(pos[0], pos[1], pos[2]);
        rim.rotation.x = Math.PI / 2;
        root.add(rim);

        // spokes
        for (let s = 0; s < 5; s++) {
            const spokeGeo = new THREE.BoxGeometry(0.02, 0.02, 0.4);
            const spoke = new THREE.Mesh(spokeGeo, chromeMat);
            spoke.position.set(pos[0], pos[1], pos[2]);
            spoke.rotation.x = Math.PI / 2;
            spoke.rotation.z = (s / 5) * Math.PI * 2;
            root.add(spoke);
        }
    });

    // Rear diffuser
    const diffuserGeo = new THREE.BoxGeometry(3.5, 0.1, 0.4);
    const diffuser = new THREE.Mesh(diffuserGeo, carbonMat);
    diffuser.position.set(0, -0.55, -2.2);
    root.add(diffuser);
    // diffuser fins
    for (let i = -1; i <= 1; i += 2) {
        const finGeo = new THREE.BoxGeometry(0.1, 0.2, 0.4);
        const fin = new THREE.Mesh(finGeo, carbonMat);
        fin.position.set(i * 1.5, -0.45, -2.2);
        root.add(fin);
    }

    // Rear wing (adjustable)
    const wingBaseGeo = new THREE.BoxGeometry(0.3, 0.1, 0.4);
    const wingBase = new THREE.Mesh(wingBaseGeo, carbonMat);
    wingBase.position.set(0, -0.3, -2.6);
    root.add(wingBase);

    const wingSpanGeo = new THREE.BoxGeometry(3.0, 0.08, 0.3);
    const wingSpan = new THREE.Mesh(wingSpanGeo, carbonMat);
    wingSpan.position.set(0, -0.1, -2.6);
    root.add(wingSpan);

    // Wing end plates
    for (let i = -1; i <= 1; i += 2) {
        const endGeo = new THREE.BoxGeometry(0.2, 0.2, 0.4);
        const end = new THREE.Mesh(endGeo, carbonMat);
        end.position.set(i * 1.5, -0.1, -2.6);
        root.add(end);
    }

    // Center-exit exhaust (dual)
    for (let i = -1; i <= 1; i += 2) {
        const pipeGeo = new THREE.CylinderGeometry(0.07, 0.07, 0.6, 16);
        const pipe = new THREE.Mesh(pipeGeo, exhaustMat);
        pipe.position.set(i * 0.2, -0.4, -2.8);
        pipe.rotation.x = Math.PI / 2;
        root.add(pipe);
    }

    // Rear window (glass)
    const rearGlassGeo = new THREE.BoxGeometry(2.2, 0.6, 0.02);
    const rearGlass = new THREE.Mesh(rearGlassGeo, glassMat);
    rearGlass.position.set(0, 0.2, -2.95);
    root.add(rearGlass);

    // Exposed mechanical elements behind glass
    const engineBlockGeo = new THREE.BoxGeometry(1.5, 0.4, 0.5);
    const engineBlock = new THREE.Mesh(engineBlockGeo, interiorMat);
    engineBlock.position.set(0, -0.1, -2.7);
    root.add(engineBlock);
    // Pipes
    for (let i = -1; i <= 1; i += 2) {
        const pipeGeo = new THREE.CylinderGeometry(0.05, 0.05, 0.8, 12);
        const pipe = new THREE.Mesh(pipeGeo, chromeMat);
        pipe.position.set(i * 0.4, -0.2, -2.3);
        pipe.rotation.z = Math.PI / 4;
        root.add(pipe);
    }

    // Front headlights (simple glass caps)
    for (let i = -1; i <= 1; i += 2) {
        const headGeo = new THREE.CylinderGeometry(0.12, 0.12, 0.05, 32);
        const head = new THREE.Mesh(headGeo, glassMat);
        head.position.set(i * 0.8, -0.1, 2.2);
        head.rotation.x = Math.PI / 2;
        root.add(head);
    }

    // Door panels (left/right)
    for (let i = -1; i <= 1; i += 2) {
        const doorGeo = new THREE.BoxGeometry(0.05, 0.8, 1.2);
        const door = new THREE.Mesh(doorGeo, paintMat);
        door.position.set(i * 1.4, 0, 0);
        root.add(door);
        // side vents on doors
        const ventGeo = new THREE.BoxGeometry(0.02, 0.3, 0.6);
        const vent = new THREE.Mesh(ventGeo, carbonMat);
        vent.position.set(i * 1.425, 0, 0);
        root.add(vent);
    }

    // Roof line (sharp angular)
    const roofGeo = new THREE.BoxGeometry(2.4, 0.1, 0.8);
    const roof = new THREE.Mesh(roofGeo, paintMat);
    roof.position.set(0, 0.5, 0);
    roof.rotation.x = Math.PI / 12;
    root.add(roof);

    // Front bumper lower lip
    const lipGeo = new THREE.BoxGeometry(4.0, 0.05, 0.2);
    const lip = new THREE.Mesh(lipGeo, carbonMat);
    lip.position.set(0, -0.55, 2.0);
    root.add(lip);

    // Rear bumper lip
    const rearLipGeo = new THREE.BoxGeometry(4.0, 0.05, 0.2);
    const rearLip = new THREE.Mesh(rearLipGeo, carbonMat);
    rearLip.position.set(0, -0.55, -2.4);
    root.add(rearLip);

    // Bolt grid on rear wing base
    for (let x = -0.6; x <= 0.6; x += 0.3) {
        for (let y = -0.2; y <= 0.2; y += 0.2) {
            const bolt = createBolt(0.015, 0.06);
            bolt.position.set(x, -0.35 + y, -2.6);
            root.add(bolt);
        }
    }

    return root;
}