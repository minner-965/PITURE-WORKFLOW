import project from './project?project';
import {Renderer} from '@motion-canvas/core';
const renderer = new Renderer(project);
let result = -1;
renderer.onFinished.subscribe(value => {result = value;});
(window as any).runRender = async () => {
  await document.fonts.ready;
  await renderer.render({...project.meta.getFullRenderingSettings(), name: project.name});
  if (result !== 0) throw new Error(`Motion Canvas renderer failed: ${result}`);
};
