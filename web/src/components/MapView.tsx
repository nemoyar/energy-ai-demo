import { useEffect, useRef } from 'react';
import L from 'leaflet';
import 'leaflet/dist/leaflet.css';
import type { Substation } from '../types';

interface MapViewProps {
  substations: Substation[];
  selectedTp: string | null;
  onSelect: (tpId: string | null) => void;
  /** Число точек высокого риска на ТП с учётом текущих фильтров очереди. */
  highRiskByTp?: Record<string, number>;
  /** Строка о текущем фильтре: показываем, что карта зависит от таблицы. */
  filterSummary?: string;
}

function markerColor(highRiskCount: number): string {
  if (highRiskCount >= 6) return '#DC2626';
  if (highRiskCount >= 1) return '#D97706';
  return '#059669';
}

export default function MapView({ substations, selectedTp, onSelect, highRiskByTp, filterSummary }: MapViewProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<L.Map | null>(null);
  const layerRef = useRef<L.LayerGroup | null>(null);

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;
    const map = L.map(containerRef.current, { attributionControl: false }).setView([56.05, 47.3], 8);
    L.control.attribution({ prefix: false }).addTo(map);
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
      attribution: '&copy; OpenStreetMap contributors',
      maxZoom: 19,
    }).addTo(map);
    mapRef.current = map;
    layerRef.current = L.layerGroup().addTo(map);
  }, []);

  useEffect(() => {
    const map = mapRef.current;
    const layer = layerRef.current;
    if (!map || !layer) return;
    layer.clearLayers();
    substations.forEach((substation) => {
      const highRiskCount = highRiskByTp?.[substation.tp_id] ?? substation.high_risk_count;
      const size = 16 + Math.min(highRiskCount * 3, 22);
      const icon = L.divIcon({
        className: '',
        html: `<div style="width:${size}px;height:${size}px;border-radius:50%;background:${markerColor(highRiskCount)};border:2px solid #fff;box-shadow:0 1px 4px rgba(15,23,42,.35);${selectedTp === substation.tp_id ? 'outline:3px solid #1D4ED8;outline-offset:2px;' : ''}display:flex;align-items:center;justify-content:center;color:#fff;font-size:10px;font-weight:700;">${highRiskCount}</div>`,
        iconSize: [size, size],
        iconAnchor: [size / 2, size / 2],
      });
      const marker = L.marker([substation.lat, substation.lon], { icon });
      marker.bindTooltip(
        `<b>${substation.tp_id}</b> · ${substation.city}<br/>Высокий риск (по фильтрам): ${highRiskCount} из ${substation.consumers_count}`,
      );
      marker.on('click', () => onSelect(substation.tp_id));
      marker.addTo(layer);
    });
  }, [substations, selectedTp, onSelect, highRiskByTp]);

  useEffect(() => {
    return () => {
      mapRef.current?.remove();
      mapRef.current = null;
    };
  }, []);

  return (
    <div className="bg-white border border-borderline rounded-xl shadow-sm overflow-hidden">
      <div className="px-4 py-3 border-b border-borderline">
        <div className="flex items-center justify-between">
          <h2 className="font-semibold text-ink">Карта ТП Чувашии</h2>
          {selectedTp && (
            <button onClick={() => onSelect(null)} className="text-sm text-accent hover:underline">
              Сбросить фильтр ТП: {selectedTp}
            </button>
          )}
        </div>
        {filterSummary && (
          <p className="text-sm text-muted mt-1">
            Карта учитывает фильтры очереди выездов: {filterSummary}. Цифра на маркере — высокий риск по этим фильтрам.
          </p>
        )}
      </div>
      <div ref={containerRef} className="h-[520px] w-full z-0" />
      <div className="px-4 py-3 flex gap-4 text-sm text-muted border-t border-borderline">
        <span><span className="inline-block w-3 h-3 rounded-full bg-high mr-1 align-middle" />≥ 6 высокого риска</span>
        <span><span className="inline-block w-3 h-3 rounded-full bg-medium mr-1 align-middle" />1–5</span>
        <span><span className="inline-block w-3 h-3 rounded-full bg-ok mr-1 align-middle" />нет</span>
      </div>
    </div>
  );
}
