import { useEffect, useRef } from "react";
import * as THREE from "three";
import { palette, type Situation } from "../theme/customsTech";

/** 机柜/GPU/算力/队列三维场景：实例化渲染 + DPR 上限 + 异常节点高亮。 */
export function Room3D({ situation, reduced }: { situation: Situation; reduced: boolean }) {
  const hostRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const host = hostRef.current;
    if (!host) return;
    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(55, host.clientWidth / host.clientHeight, 0.1, 100);
    camera.position.set(0, 6, 12);
    const renderer = new THREE.WebGLRenderer({ antialias: true });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    renderer.setSize(host.clientWidth, host.clientHeight);
    host.appendChild(renderer.domElement);

    const rackGeometry = new THREE.BoxGeometry(0.6, 1.4, 0.6);
    const rackMaterial = new THREE.MeshStandardMaterial({ color: palette.violet });
    const alertMaterial = new THREE.MeshStandardMaterial({ color: palette.red });
    const instanceCount = Math.min(situation.racks, 24);
    const racks = new THREE.InstancedMesh(rackGeometry, rackMaterial, instanceCount);
    const matrix = new THREE.Matrix4();
    for (let i = 0; i < instanceCount; i += 1) {
      matrix.setPosition((i % 6) * 1.2 - 3, 0.7, Math.floor(i / 6) * 1.2 - 2);
      racks.setMatrixAt(i, matrix);
      if (i < situation.alerts) racks.setColorAt(i, new THREE.Color(palette.red));
    }
    racks.instanceMatrix.needsUpdate = true;
    scene.add(racks);

    const alertLight = new THREE.PointLight(alertMaterial.color, 1.4, 12);
    alertLight.position.set(0, 4, 0);
    scene.add(alertLight, new THREE.AmbientLight(0xffffff, 0.6));
    scene.add(new THREE.GridHelper(20, 20, palette.grid, palette.grid));

    let frame = 0;
    let animation = 0;
    const render = () => {
      if (!reduced) {
        frame += 0.004;
        camera.position.x = Math.sin(frame) * 2;
        camera.lookAt(0, 0.5, 0);
      }
      renderer.render(scene, camera);
      animation = requestAnimationFrame(render);
    };
    render();

    const observer = new ResizeObserver(() => {
      if (!host.clientWidth || !host.clientHeight) return;
      camera.aspect = host.clientWidth / host.clientHeight;
      camera.updateProjectionMatrix();
      renderer.setSize(host.clientWidth, host.clientHeight);
    });
    observer.observe(host);

    return () => {
      cancelAnimationFrame(animation);
      observer.disconnect();
      renderer.dispose();
      rackGeometry.dispose();
      rackMaterial.dispose();
      if (renderer.domElement.parentNode === host) host.removeChild(renderer.domElement);
    };
  }, [situation.racks, situation.alerts, reduced]);

  return <div ref={hostRef} aria-label="3D 机房态势" style={{ width: "100%", height: "100%" }} />;
}
