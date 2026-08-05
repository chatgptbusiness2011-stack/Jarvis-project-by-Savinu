// 3D Forge model: a vintage brass telescope on a wooden tripod
// generated 2026-07-03 19:26:01
function buildObject(THREE, scene) {
    const root = new THREE.Group();
    const parts = [];
    parts.push(new THREE.Cylinder({ radius: 0.4, height: 1.5, sideFace: THREE.Box });
    parts.push(new THREE.Cylinder({ radius: 0.3, height: 0.8 });
    parts.push(new THREE.Sphere({ radius: 0.5 });
    parts.push(new THREE.Cone({ radius: 0.2, height: 1.2 });
    parts.push(new THREE.Sphere({ radius: 0.6 });
    parts.push(new THREE.Cylinder({ radius: 0.1, height: 0.5 });
    parts.push(new THREE.Cone({ radius: 0.3, height: 0.7 });
    parts.push(new THREE.Sphere({ radius: 0.4 });
    parts.push(new THREE.Cylinder({ radius: 0.25, height: 1 });
    parts.push(new THREE.Sphere({ radius: 0.7 });
    parts.push(new THREE.Cone({ radius: 0.5, height: 1.5 });
    parts.push(new THREE.Sphere({ radius: 0.3 });
    parts.push(new THREE.Torus({ radius: 0.3, height: 0.5 });
    parts.push(new THREE.Cylinder({ radius: 0.15, height: 0.6 });
    parts.push(new THREE.Sphere({ radius: 0.9 });
    parts.push(new THREE.Cylinder({ radius: 0.4, height: 1 });
    for (let i = 0; i < 10; i++) parts.push(new THREE.Sphere({ radius: 0.3 });
    root.push(...parts);
    return root;
}