import {defineRouteMiddleware} from '@astrojs/starlight/route-data';
import {sections} from './panels';

export const onRequest = defineRouteMiddleware(({locals}) => {
  const {entry,toc} = locals.starlightRoute;
  if (entry.id === 'reference/workspace-panels' && toc) {
    for (const stage of sections.keys()) {
      toc.items.push({depth:2, slug:'section-'+stage.toLowerCase(), text:stage, children:[]});
    }
  }
});
