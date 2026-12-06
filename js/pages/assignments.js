/* Existing route, now rendered by the shared workbench page. */
import { render as renderWorkbench } from './workbench.js';
export function render() { return renderWorkbench({ assignmentsOnly: true }); }
