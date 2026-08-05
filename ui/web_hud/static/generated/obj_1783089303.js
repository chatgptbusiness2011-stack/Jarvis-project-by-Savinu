// 3D Forge model: a vintage brass telescope on a wooden tripod
// generated 2026-07-03 20:05:57
function buildObject(THREE, scene) {
    const root = new THREE.Group();
    const brassMaterial = new THREE.MeshStandardMaterial({ color: 0xCD7F32, metalness: 0.8, roughness: 0.2 });
    const woodMaterial = new THREE.MeshStandardMaterial({ color: 0x8B4513, metalness: 0.1, roughness: 0.7 });
    const glassMaterial = new THREE.MeshPhysicalMaterial({ color: 0xADD8E6, metalness: 0, roughness: 0.1, transmission: 0.9, transparent: true, opacity: 0.9 });
    const rubberMaterial = new THREE.MeshStandardMaterial({ color: 0x1a1a1a, metalness: 0, roughness: 0.95 });
    const chromeMaterial = new THREE.MeshStandardMaterial({ color: 0xC0C0C0, metalness: 1, roughness: 0.1 });

    // Tripod legs
    const legGeometry = new THREE.CylinderGeometry(0.05, 0.08, 1.2, 8);
    const legs = new THREE.Group();
    for (let i = 0; i < 3; i++) {
        const leg = new THREE.Mesh(legGeometry, woodMaterial);
        leg.rotation.y = i * Math.PI * 2 / 3;
        leg.position.set(0, -0.6, 0);
        legs.add(leg);
    }
    root.add(legs);

    // Central hub
    const hubGeometry = new THREE.CylinderGeometry(0.08, 0.08, 0.05, 16);
    const hub = new THREE.Mesh(hubGeometry, brassMaterial);
    hub.position.set(0, 0.6, 0);
    root.add(hub);

    // Central column
    const columnGeometry = new THREE.CylinderGeometry(0.03, 0.03, 0.8, 12);
    const column = new THREE.Mesh(columnGeometry, brassMaterial);
    column.position.set(0, 0.65, 0);
    root.add(column);

    // Telescope body
    const tubeGeometry = new THREE.CylinderGeometry(0.06, 0.07, 1.5, 24);
    const tube = new THREE.Mesh(tubeGeometry, brassMaterial);
    tube.position.set(0, 1.5, 0);
    tube.rotation.z = Math.PI / 2;
    root.add(tube);

    // Objective lens
    const objectiveGeometry = new THREE.SphereGeometry(0.12, 32, 32);
    const objective = new THREE.Mesh(objectiveGeometry, glassMaterial);
    objective.position.set(0.75, 1.5, 0);
    objective.rotation.z = Math.PI / 2;
    root.add(objective);

    // Objective housing
    const housingGeometry = new THREE.CylinderGeometry(0.13, 0.13, 0.05, 32);
    const housing = new THREE.Mesh(housingGeometry, brassMaterial);
    housing.position.set(0.75, 1.5, 0);
    housing.rotation.z = Math.PI / 2;
    root.add(housing);

    // Eyepiece
    const eyepieceGeometry = new THREE.CylinderGeometry(0.04, 0.04, 0.15, 16);
    const eyepiece = new THREE.Mesh(eyepieceGeometry, brassMaterial);
    eyepiece.position.set(-0.85, 1.5, 0);
    eyepiece.rotation.z = Math.PI / 2;
    root.add(eyepiece);

    // Eyepiece lens
    const eyepieceLensGeometry = new THREE.SphereGeometry(0.03, 24, 24);
    const eyepieceLens = new THREE.Mesh(eyepieceLensGeometry, glassMaterial);
    eyepieceLens.position.set(-0.9, 1.5, 0);
    eyepieceLens.rotation.z = Math.PI / 2;
    root.add(eyepieceLens);

    // Mount bracket
    const bracketGeometry = new THREE.CylinderGeometry(0.05, 0.05, 0.1, 16);
    const bracket = new THREE.Mesh(bracketGeometry, brassMaterial);
    bracket.position.set(0, 1.6, 0);
    bracket.rotation.z = Math.PI / 2;
    root.add(bracket);

    // Mount bolts
    const boltGeometry = new THREE.CylinderGeometry(0.01, 0.01, 0.03, 8);
    for (let i = 0; i < 4; i++) {
        const bolt = new THREE.Mesh(boltGeometry, chromeMaterial);
        bolt.position.set(0.06 * Math.cos(i * Math.PI / 2), 1.6, 0.06 * Math.sin(i * Math.PI / 2));
        bolt.rotation.z = Math.PI / 2;
        root.add(bolt);
    }

    // Diagonal mirror
    const mirrorGeometry = new THREE.BoxGeometry(0.02, 0.08, 0.02);
    const mirror = new THREE.Mesh(mirrorGeometry, brassMaterial);
    mirror.position.set(0, 1.4, 0.05);
    mirror.rotation.set(0, 0, Math.PI / 4);
    root.add(mirror);

    // Focus knobs
    const knobGeometry = new THREE.SphereGeometry(0.02, 16, 16);
    for (let i = 0; i < 2; i++) {
        const knob = new THREE.Mesh(knobGeometry, rubberMaterial);
        knob.position.set(-0.5 + i * 0.5, 1.5, 0.05);
        root.add(knob);
    }

    // Panel lines on tube
    const lineGeometry = new THREE.BoxGeometry(0.002, 0.07, 0.01);
    for (let i = 0; i < 5; i++) {
        const line = new THREE.Mesh(lineGeometry, brassMaterial);
        line.position.set(0.1 * i - 0.2, 1.5, 0);
        line.rotation.z = Math.PI / 2;
        root.add(line);
    }

    // Vent holes on objective housing
    const ventGeometry = new THREE.CylinderGeometry(0.005, 0.005, 0.01, 8);
    for (let i = 0; i < 8; i++) {
        const vent = new THREE.Mesh(ventGeometry, brassMaterial);
        vent.position.set(0.75 + 0.03 * Math.cos(i * Math.PI / 4), 1.5, 0.03 * Math.sin(i * Math.PI / 4));
        vent.rotation.z = Math.PI / 2;
        root.add(vent);
    }

    // Tripod leg bolts
    for (let i = 0; i < 3; i++) {
        const legBolt = new THREE.Mesh(boltGeometry, chromeMaterial);
        legBolt.position.set(0.1 * Math.cos(i * Math.PI * 2 / 3), 0.55, 0.1 * Math.sin(i * Math.PI * 2 / 3));
        root.add(legBolt);
    }

    // Tripod foot pads
    const footGeometry = new THREE.CylinderGeometry(0.03, 0.03, 0.02, 8);
    for (let i = 0; i < 3; i++) {
        const foot = new THREE.Mesh(footGeometry, rubberMaterial);
        foot.position.set(0.15 * Math.cos(i * Math.PI * 2 / 3), -0.6, 0.15 * Math.sin(i * Math.PI * 2 / 3));
        root.add(foot);
    }

    // Brass trim on tube
    const trimGeometry = new THREE.RingGeometry(0.065, 0.07, 32);
    const trim = new THREE.Mesh(trimGeometry, brassMaterial);
    trim.position.set(0, 1.5, 0);
    trim.rotation.z = Math.PI / 2;
    root.add(trim);

    // Eyepiece ring
    const eyepieceRingGeometry = new THREE.RingGeometry(0.035, 0.045, 32);
    const eyepieceRing = new THREE.Mesh(eyepieceRingGeometry, brassMaterial);
    eyepieceRing.position.set(-0.85, 1.5, 0);
    eyepieceRing.rotation.z = Math.PI / 2;
    root.add(eyepieceRing);

    // Objective ring
    const objectiveRingGeometry = new THREE.RingGeometry(0.115, 0.125, 32);
    const objectiveRing = new THREE.Mesh(objectiveRingGeometry, brassMaterial);
    objectiveRing.position.set(0.75, 1.5, 0);
    objectiveRing.rotation.z = Math.PI / 2;
    root.add(objectiveRing);

    return root;
}