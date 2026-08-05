// 3D Forge model: a vintage brass telescope on a wooden tripod
// generated 2026-07-03 19:57:37
function buildObject(THREE, scene) {
    const root = new THREE.Group();

    // Materials
    const brassMat = new THREE.MeshPhysicalMaterial({ color: 0xb5a642, metalness: 0.85, roughness: 0.25, clearcoat: 0.3, clearcoatRoughness: 0.2 });
    const brassDarkMat = new THREE.MeshPhysicalMaterial({ color: 0x998822, metalness: 0.8, roughness: 0.35 });
    const brassPolishedMat = new THREE.MeshPhysicalMaterial({ color: 0xc9b85a, metalness: 0.95, roughness: 0.1, clearcoat: 0.5, clearcoatRoughness: 0.1 });
    const woodMat = new THREE.MeshStandardMaterial({ color: 0x5d4037, roughness: 0.7, metalness: 0.0 });
    const woodDarkMat = new THREE.MeshStandardMaterial({ color: 0x3e2723, roughness: 0.75, metalness: 0.0 });
    const glassMat = new THREE.MeshPhysicalMaterial({ color: 0xffffff, metalness: 0.0, roughness: 0.02, transmission: 0.95, transparent: true, thickness: 0.05, ior: 1.52 });
    const leatherMat = new THREE.MeshStandardMaterial({ color: 0x2d1b0e, roughness: 0.9, metalness: 0.0 });
    const blackMat = new THREE.MeshStandardMaterial({ color: 0x1a1a1a, roughness: 0.4, metalness: 0.8 });
    const screwMat = new THREE.MeshPhysicalMaterial({ color: 0x888888, metalness: 0.9, roughness: 0.2 });
    const knurlMat = new THREE.MeshPhysicalMaterial({ color: 0xa09030, metalness: 0.85, roughness: 0.3 });

    // Reusable geometries
    const boltGeo = new THREE.CylinderGeometry(0.012, 0.012, 0.025, 6);
    const nutGeo = new THREE.CylinderGeometry(0.018, 0.018, 0.01, 6);
    const washerGeo = new THREE.CylinderGeometry(0.02, 0.012, 0.003, 12);

    // ============================================================
    // TELESCOPE TUBE ASSEMBLY
    // ============================================================
    const tubeGroup = new THREE.Group();

    // Main tube body
    const tubeGeo = new THREE.CylinderGeometry(0.12, 0.12, 2.2, 32);
    const tube = new THREE.Mesh(tubeGeo, brassMat);
    tube.position.y = 1.1;
    tubeGroup.add(tube);

    // Decorative trim rings along tube
    const trimGeo = new THREE.TorusGeometry(0.122, 0.006, 8, 32);
    for (let i = 0; i < 5; i++) {
        const trim = new THREE.Mesh(trimGeo, brassPolishedMat);
        trim.rotation.x = Math.PI / 2;
        trim.position.y = 0.2 + i * 0.45;
        tubeGroup.add(trim);
    }

    // Dew shield (front extension)
    const dewGeo = new THREE.CylinderGeometry(0.14, 0.13, 0.25, 32);
    const dewShield = new THREE.Mesh(dewGeo, brassDarkMat);
    dewShield.position.y = 2.325;
    tubeGroup.add(dewShield);

    // Dew shield lip
    const dewLipGeo = new THREE.TorusGeometry(0.142, 0.005, 8, 32);
    const dewLip = new THREE.Mesh(dewLipGeo, brassPolishedMat);
    dewLip.rotation.x = Math.PI / 2;
    dewLip.position.y = 2.45;
    tubeGroup.add(dewLip);

    // Objective lens cell
    const objCellGeo = new THREE.CylinderGeometry(0.125, 0.125, 0.06, 32);
    const objCell = new THREE.Mesh(objCellGeo, brassPolishedMat);
    objCell.position.y = 2.27;
    tubeGroup.add(objCell);

    // Objective lens retaining ring
    const retRingGeo = new THREE.TorusGeometry(0.11, 0.008, 8, 32);
    const retRing = new THREE.Mesh(retRingGeo, brassPolishedMat);
    retRing.rotation.x = Math.PI / 2;
    retRing.position.y = 2.27;
    tubeGroup.add(retRing);

    // Objective glass
    const objGlassGeo = new THREE.CylinderGeometry(0.105, 0.105, 0.015, 32);
    const objGlass = new THREE.Mesh(objGlassGeo, glassMat);
    objGlass.position.y = 2.27;
    tubeGroup.add(objGlass);

    // Front lens cap
    const capGeo = new THREE.CylinderGeometry(0.145, 0.145, 0.04, 32);
    const frontCap = new THREE.Mesh(capGeo, brassDarkMat);
    frontCap.position.y = 2.49;
    tubeGroup.add(frontCap);
    const capTopGeo = new THREE.CircleGeometry(0.145, 32);
    const capTop = new THREE.Mesh(capTopGeo, brassDarkMat);
    capTop.rotation.x = -Math.PI / 2;
    capTop.position.y = 2.51;
    tubeGroup.add(capTop);

    // Tube mounting bands (two rings that clamp to tripod)
    const bandGeo = new THREE.TorusGeometry(0.13, 0.012, 8, 32);
    const bandPositions = [0.6, 1.6];
    bandPositions.forEach(y => {
        const band = new THREE.Mesh(bandGeo, brassMat);
        band.rotation.x = Math.PI / 2;
        band.position.y = y;
        tubeGroup.add(band);
        // Band bolts
        for (let b = 0; b < 2; b++) {
            const angle = b * Math.PI;
            const bolt = new THREE.Mesh(boltGeo, screwMat);
            bolt.position.set(Math.cos(angle) * 0.13, y, Math.sin(angle) * 0.13);
            bolt.rotation.z = angle;
            tubeGroup.add(bolt);
            const nut = new THREE.Mesh(nutGeo, screwMat);
            nut.position.copy(bolt.position);
            nut.position.y += 0.018;
            tubeGroup.add(nut);
        }
    });

    // Focuser assembly (rear)
    const focuserBaseGeo = new THREE.CylinderGeometry(0.13, 0.13, 0.08, 32);
    const focuserBase = new THREE.Mesh(focuserBaseGeo, brassMat);
    focuserBase.position.y = 0.04;
    tubeGroup.add(focuserBase);

    // Focuser drawtube
    const drawGeo = new THREE.CylinderGeometry(0.105, 0.105, 0.15, 32);
    const drawtube = new THREE.Mesh(drawGeo, brassPolishedMat);
    drawtube.position.y = -0.035;
    tubeGroup.add(drawtube);

    // Focuser knobs (rack and pinion)
    const knobGeo = new THREE.CylinderGeometry(0.045, 0.045, 0.03, 24);
    const knobPositions = [
        { x: 0.11, z: 0.08 },
        { x: -0.11, z: 0.08 },
        { x: 0.11, z: -0.08 },
        { x: -0.11, z: -0.08 }
    ];
    knobPositions.forEach(pos => {
        const knob = new THREE.Mesh(knobGeo, knurlMat);
        knob.position.set(pos.x, 0.0, pos.z);
        knob.rotation.x = Math.PI / 2;
        tubeGroup.add(knob);
        // Knurled texture simulation - small ridges
        for (let r = 0; r < 12; r++) {
            const ridgeGeo = new THREE.BoxGeometry(0.002, 0.03, 0.002);
            const ridge = new THREE.Mesh(ridgeGeo, knurlMat);
            const angle = (r / 12) * Math.PI * 2;
            ridge.position.set(
                pos.x + Math.cos(angle) * 0.04,
                0.0,
                pos.z + Math.sin(angle) * 0.04
            );
            ridge.rotation.y = angle;
            tubeGroup.add(ridge);
        }
    });

    // Focuser lock screw
    const lockScrewGeo = new THREE.CylinderGeometry(0.01, 0.01, 0.03, 8);
    const lockScrew = new THREE.Mesh(lockScrewGeo, screwMat);
    lockScrew.position.set(0.13, 0.02, 0);
    tubeGroup.add(lockScrew);
    const lockHeadGeo = new THREE.CylinderGeometry(0.018, 0.018, 0.01, 8);
    const lockHead = new THREE.Mesh(lockHeadGeo, screwMat);
    lockHead.position.set(0.13, 0.035, 0);
    tubeGroup.add(lockHead);

    // Eyepiece assembly
    const eyeBarrelGeo = new THREE.CylinderGeometry(0.095, 0.095, 0.12, 32);
    const eyeBarrel = new THREE.Mesh(eyeBarrelGeo, brassPolishedMat);
    eyeBarrel.position.y = -0.14;
    tubeGroup.add(eyeBarrel);

    // Eyepiece lens
    const eyeGlassGeo = new THREE.CylinderGeometry(0.085, 0.085, 0.012, 32);
    const eyeGlass = new THREE.Mesh(eyeGlassGeo, glassMat);
    eyeGlass.position.y = -0.2;
    tubeGroup.add(eyeGlass);

    // Eyepiece eye cup
    const eyeCupGeo = new THREE.CylinderGeometry(0.105, 0.115, 0.05, 32);
    const eyeCup = new THREE.Mesh(eyeCupGeo, leatherMat);
    eyeCup.position.y = -0.165;
    tubeGroup.add(eyeCup);

    // Rear lens cap
    const rearCap = new THREE.Mesh(capGeo, brassDarkMat);
    rearCap.position.y = -0.22;
    tubeGroup.add(rearCap);
    const rearCapTop = new THREE.Mesh(capTopGeo, brassDarkMat);
    rearCapTop.rotation.x = -Math.PI / 2;
    rearCapTop.position.y = -0.2;
    tubeGroup.add(rearCapTop);

    // Finderscope (smaller tube on side)
    const finderGroup = new THREE.Group();
    const finderTubeGeo = new THREE.CylinderGeometry(0.025, 0.025, 0.5, 16);
    const finderTube = new THREE.Mesh(finderTubeGeo, brassMat);
    finderTube.position.set(0, 0.25, 0);
    finderGroup.add(finderTube);

    // Finderscope objective
    const finderObjGeo = new THREE.CylinderGeometry(0.028, 0.028, 0.03, 16);
    const finderObj = new THREE.Mesh(finderObjGeo, brassPolishedMat);
    finderObj.position.set(0, 0.515, 0);
    finderGroup.add(finderObj);
    const finderGlassGeo = new THREE.CylinderGeometry(0.022, 0.022, 0.01, 16);
    const finderGlass = new THREE.Mesh(finderGlassGeo, glassMat);
    finderGlass.position.set(0, 0.515, 0);
    finderGroup.add(finderGlass);

    // Finderscope eyepiece
    const finderEyeGeo = new THREE.CylinderGeometry(0.026, 0.026, 0.04, 16);
    const finderEye = new THREE.Mesh(finderEyeGeo, brassPolishedMat);
    finderEye.position.set(0, -0.02, 0);
    finderGroup.add(finderEye);

    // Finderscope brackets (two rings)
    const bracketGeo = new THREE.TorusGeometry(0.027, 0.005, 6, 16);
    [0.1, 0.4].forEach(y => {
        const bracket = new THREE.Mesh(bracketGeo, brassMat);
        bracket.rotation.x = Math.PI / 2;
        bracket.position.y = y;
        finderGroup.add(bracket);
    });

    // Mount finderscope on main tube
    finderGroup.position.set(0.14, 1.8, 0);
    finderGroup.rotation.z = -0.15;
    tubeGroup.add(finderGroup);

    // Finderscope adjustment screws (3 pairs)
    for (let i = 0; i < 3; i++) {
        const angle = (i / 3) * Math.PI * 2;
        for (let side = -1; side <= 1; side += 2) {
            const adjScrew = new THREE.Mesh(boltGeo, screwMat);
            adjScrew.position.set(
                0.14 + Math.cos(angle) * 0.035,
                1.8 + Math.sin(angle) * 0.035 + (side === 1 ? 0.15 : -0.15),
                Math.sin(angle) * 0.035
            );
            adjScrew.lookAt(0.14, 1.8, 0);
            adjScrew.rotation.x += Math.PI / 2;
            tubeGroup.add(adjScrew);
        }
    }

    // ============================================================
    // TRIPOD
    // ============================================================
    const tripodGroup = new THREE.Group();

    // Central column
    const columnGeo = new THREE.CylinderGeometry(0.05, 0.07, 0.8, 16);
    const column = new THREE.Mesh(columnGeo, woodMat);
    column.position.y = 0.4;
    tripodGroup.add(column);

    // Column brass ferrule at bottom of column
    const colFerruleGeo = new THREE.CylinderGeometry(0.072, 0.072, 0.02, 16);
    const colFerrule = new THREE.Mesh(colFerruleGeo, brassMat);
    colFerrule.position.y = 0.01;
    tripodGroup.add(colFerrule);

    // Column top brass cap
    const colCapGeo = new THREE.CylinderGeometry(0.052, 0.052, 0.025, 16);
    const colCap = new THREE.Mesh(colCapGeo, brassPolishedMat);
    colCap.position.y = 0.8125;
    tripodGroup.add(colCap);

    // Column height adjustment rack
    const rackGeo = new THREE.BoxGeometry(0.015, 0.6, 0.01);
    const rack = new THREE.Mesh(rackGeo, brassMat);
    rack.position.set(0.06, 0.4, 0);
    tripodGroup.add(rack);
    // Rack teeth
    for (let t = 0; t < 30; t++) {
        const toothGeo = new THREE.BoxGeometry(0.02, 0.008, 0.012);
        const tooth = new THREE.Mesh(toothGeo, brassMat);
        tooth.position.set(0.075, -0.28 + t * 0.02, 0);
        tripodGroup.add(tooth);
    }

    // Tripod head (mounting platform)
    const headGeo = new THREE.CylinderGeometry(0.1, 0.1, 0.06, 24);
    const head = new THREE.Mesh(headGeo, brassMat);
    head.position.y = 0.84;
    tripodGroup.add(head);

    // Head top plate
    const plateGeo = new THREE.CylinderGeometry(0.12, 0.12, 0.015, 24);
    const plate = new THREE.Mesh(plateGeo, brassPolishedMat);
    plate.position.y = 0.8825;
    tripodGroup.add(plate);

    // Altitude adjustment (tilt mechanism)
    const altAxisGeo = new THREE.CylinderGeometry(0.015, 0.015, 0.25, 12);
    const altAxis = new THREE.Mesh(altAxisGeo, screwMat);
    altAxis.position.set(0, 0.9, 0.12);
    altAxis.rotation.x = Math.PI / 2;
    tripodGroup.add(altAxis);

    // Altitude worm gear housing
    const wormGeo = new THREE.BoxGeometry(0.06, 0.04, 0.06);
    const wormHousing = new THREE.Mesh(wormGeo, brassMat);
    wormHousing.position.set(0, 0.9, 0.25);
    tripodGroup.add(wormHousing);

    // Altitude knob
    const altKnobGeo = new THREE.CylinderGeometry(0.035, 0.035, 0.025, 16);
    const altKnob = new THREE.Mesh(altKnobGeo, knurlMat);
    altKnob.position.set(0, 0.9, 0.3);
    altKnob.rotation.x = Math.PI / 2;
    tripodGroup.add(altKnob);

    // Azimuth adjustment (base rotation)
    const aziBaseGeo = new THREE.CylinderGeometry(0.13, 0.15, 0.05, 24);
    const aziBase = new THREE.Mesh(aziBaseGeo, brassMat);
    aziBase.position.y = 0.025;
    tripodGroup.add(aziBase);

    // Azimuth clamp knob
    const aziKnob = new THREE.Mesh(altKnobGeo, knurlMat);
    aziKnob.position.set(0.15, 0.025, 0);
    aziKnob.rotation.z = Math.PI / 2;
    tripodGroup.add(aziKnob);

    // Bubble level on head
    const levelGeo = new THREE.CylinderGeometry(0.012, 0.012, 0.008, 16);
    const level = new THREE.Mesh(levelGeo, brassMat);
    level.position.set(0.07, 0.895, 0.07);
    tripodGroup.add(level);
    const levelGlass = new THREE.Mesh(new THREE.SphereGeometry(0.01, 8, 8), glassMat);
    levelGlass.position.set(0.07, 0.9, 0.07);
    levelGlass.scale.set(1, 0.5, 1);
    tripodGroup.add(levelGlass);

    // Three legs
    const legGeo = new THREE.CylinderGeometry(0.035, 0.02, 1.5, 8, 1, true);
    const legSpread = 0.8;
    const legAngle = Math.atan(legSpread / 1.5);

    for (let i = 0; i < 3; i++) {
        const angle = (i / 3) * Math.PI * 2;
        const legGroup = new THREE.Group();

        // Main leg
        const leg = new THREE.Mesh(legGeo, woodMat);
        leg.position.y = 0.75;
        legGroup.add(leg);

        // Leg brass ferrule (bottom tip)
        const ferruleGeo = new THREE.CylinderGeometry(0.022, 0.022, 0.04, 12);
        const ferrule = new THREE.Mesh(ferruleGeo, brassMat);
        ferrule.position.y = 0.02;
        legGroup.add(ferrule);
        const ferruleTipGeo = new THREE.ConeGeometry(0.022, 0.03, 12);
        const ferruleTip = new THREE.Mesh(ferruleTipGeo, brassPolishedMat);
        ferruleTip.position.y = 0.005;
        legGroup.add(ferruleTip);

        // Leg top brass fitting
        const topFitGeo = new THREE.CylinderGeometry(0.037, 0.037, 0.05, 12);
        const topFit = new THREE.Mesh(topFitGeo, brassMat);
        topFit.position.y = 1.475;
        legGroup.add(topFit);

        // Leg brace attachment point
        const braceFitGeo = new THREE.CylinderGeometry(0.018, 0.018, 0.03, 8);
        const braceFit = new THREE.Mesh(braceFitGeo, brassMat);
        braceFit.position.set(0, 0.6, 0);
        legGroup.add(braceFit);

        // Position and rotate leg
        legGroup.position.set(
            Math.sin(angle) * 0.07,
            0,
            Math.cos(angle) * 0.07
        );
        legGroup.rotation.z = -legAngle;
        legGroup.rotation.y = angle;

        tripodGroup.add(legGroup);
    }

    // Leg braces (spreaders)
    const braceGeo = new THREE.CylinderGeometry(0.015, 0.015, 0.7, 8);
    for (let i = 0; i < 3; i++) {
        const angle = (i / 3) * Math.PI * 2;
        const nextAngle = ((i + 1) / 3) * Math.PI * 2;
        const brace = new THREE.Mesh(braceGeo, woodDarkMat);
        const midAngle = angle + Math.PI / 3;
        brace.position.set(
            Math.sin(midAngle) * 0.45,
            0.55,
            Math.cos(midAngle) * 0.45
        );
        brace.rotation.z = Math.PI / 2;
        brace.rotation.y = midAngle;
        tripodGroup.add(brace);

        // Brass brace fittings
        [0, 1].forEach(end => {
            const fit = new THREE.Mesh(braceFitGeo, brassMat);
            const a = end === 0 ? angle : nextAngle;
            fit.position.set(
                Math.sin(a) * 0.45,
                0.55,
                Math.cos(a) * 0.45
            );
            tripodGroup.add(fit);
        });
    }

    // Chain/strap between legs (simulated as torus segments)
    const chainGeo = new THREE.TorusGeometry(0.4, 0.004, 6, 24);
    const chain = new THREE.Mesh(chainGeo, blackMat);
    chain.rotation.x = Math.PI / 2;
    chain.position.y = 0.3;
    tripodGroup.add(chain);

    // ============================================================
    // MOUNT TELESCOPE ON TRIPOD
    // ============================================================
    // The telescope sits in the mounting bands on the tripod head
    tubeGroup.position.y = 0.95; // sits on tripod head
    tubeGroup.rotation.x = -0.2; // slight upward angle

    // Add mounting bolts through bands to head
    for (let i = 0; i < 2; i++) {
        const mountBolt = new THREE.Mesh(boltGeo, screwMat);
        mountBolt.position.set(
            (i === 0 ? -0.08 : 0.08),
            0.95,
            0.13
        );
        tripodGroup.add(mountBolt);
        const mountNut = new THREE.Mesh(nutGeo, screwMat);
        mountNut.position.copy(mountBolt.position);
        mountNut.position.y -= 0.03;
        tripodGroup.add(mountNut);
    }

    // ============================================================
    // DECORATIVE DETAILS
    // ============================================================
    // Engraving plates on tube
    const plateGeo = new THREE.BoxGeometry(0.15, 0.04, 0.003);
    const plateMat = new THREE.MeshPhysicalMaterial({ color: 0x887722, metalness: 0.8, roughness: 0.3 });
    const makerPlate = new THREE.Mesh(plateGeo, plateMat);
    makerPlate.position.set(0, 1.1, 0.123);
    tubeGroup.add(makerPlate);

    // Serial number plate
    const snPlate = new THREE.Mesh(plateGeo, plateMat);
    snPlate.position.set(0, 0.7, 0.123);
    tubeGroup.add(snPlate);

    // Tripod maker's mark on head
    const tripodPlate = new THREE.Mesh(new THREE.CircleGeometry(0.03, 16), plateMat);
    tripodPlate.rotation.x = -Math.PI / 2;
    tripodPlate.position.set(0, 0.883, 0.09);
    tripodGroup.add(tripodPlate);

    // Add all to root
    root.add(tubeGroup);
    root.add(tripodGroup);

    // Center the whole assembly
    root.position.y = -0.1;

    return root;
}