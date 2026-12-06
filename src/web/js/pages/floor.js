/* 楼层页（界面设计 §9，REQ-018 / REQ-019）：按区域分组 + 三态筛选 + 座位号检索。
 * 状态筛选与检索在前端内存完成（接口设计 §4.5）。 */

import { el } from '../core/dom.js';
import { copy } from '../core/copy.js';
import { api } from '../core/api.js';
import { rerender } from '../core/render.js';
import { navigate } from '../core/router.js';
import { state } from '../core/store.js';
import { emptyState } from '../templates/card.js';
import { searchInput, segmented, selectInput, toolbar } from '../templates/filter-bar.js';
import { skeletonRows } from '../templates/list-row.js';
import { sectionTitle, shell } from '../templates/shell.js';
import { statusBar } from '../templates/status-bar.js';
import { seatGrid } from '../templates/seat-cell.js';

const detailCache = new Map();
let loadingId = null;
let errorId = null;
let currentFloor = null;

export async function ensure(floorId) {
  currentFloor = floorId;
  if (detailCache.has(floorId) || loadingId === floorId) return;
  loadingId = floorId;
  errorId = null;
  try {
    const detail = await api.floor(floorId);
    detailCache.set(floorId, detail);
  } catch (error) {
    errorId = floorId;
  } finally {
    loadingId = null;
    rerender();
  }
}

function floorOf() {
  const data = state.data || {};
  const floors = (data.library && data.library.floors) || [];
  return floors.find((floor) => floor.id === currentFloor) || null;
}

function areaOptions(detail) {
  const options = [{ value: 'all', label: copy.floor.areaAll }];
  (detail.areas || []).forEach((area) => options.push({ value: area.id, label: area.name }));
  return options;
}

function filterSeats(seats, filters) {
  return seats.filter((seat) => {
    if (filters.status !== 'all' && seat.status !== filters.status) return false;
    if (filters.query && !seat.number.includes(filters.query)) return false;
    return true;
  });
}

export function render() {
  const data = state.data || {};
  const floor = floorOf();
  const filters = state.filters.floor;
  const detail = detailCache.get(currentFloor);

  const filtersNode = toolbar({
    filters: [
      segmented(
        [
          { value: 'all', label: copy.floor.filter.all },
          { value: 'available', label: copy.floor.filter.available },
          { value: 'occupied', label: copy.floor.filter.occupied },
          { value: 'unknown', label: copy.floor.filter.unknown },
        ],
        filters.status,
        (value) => {
          filters.status = value;
          rerender();
        }
      ),
    ],
    controls: [
      detail
        ? selectInput(
            areaOptions(detail),
            filters.area,
            (value) => {
              filters.area = value;
              rerender();
            },
            copy.seats.areas
          )
        : null,
      searchInput(copy.floor.search, filters.query, (value) => {
        filters.query = value.trim();
        rerender();
      }),
    ].filter(Boolean),
  });

  filtersNode.classList.add('floor-toolbar');

  const content = [];
  if (!detail) {
    content.push(errorId === currentFloor ? emptyState({ iconName: 'seat', text: copy.seats.empty }) : skeletonRows(3));
  } else {
    const areas = (detail.areas || []).filter(
      (area) => filters.area === 'all' || area.id === filters.area
    );
    areas.forEach((area) => {
      if (area.state === 'unread') {
        content.push(
          el('div', { className: 'stack' }, [
            sectionTitle(area.name, copy.common.unread),
            emptyState({ iconName: 'seat', text: copy.common.unread }),
          ])
        );
        return;
      }
      const seats = filterSeats(area.seats || [], filters);
      content.push(
        el('div', { className: 'stack' }, [
          sectionTitle(area.name, `${seats.length}`),
          seats.length
            ? seatGrid(seats)
            : emptyState({ iconName: 'search', text: copy.floor.empty }),
        ])
      );
    });
  }

  return shell({
    statusBar: statusBar(data),
    title: floor ? floor.name : copy.floor.title,
    back: true,
    onBack: () => navigate('/seats'),
    toolbar: filtersNode,
    content,
    activeNav: 'seats',
  });
}

export function reset() {
  detailCache.clear();
  currentFloor = null;
  loadingId = null;
  errorId = null;
}
