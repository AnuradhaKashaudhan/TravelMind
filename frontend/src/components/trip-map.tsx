"use client";

import { useEffect } from "react";
import L from "leaflet";
import {
  MapContainer,
  Marker,
  Polyline,
  Popup,
  TileLayer,
  useMap,
} from "react-leaflet";
import type { LatLngBoundsExpression } from "leaflet";
import type { Itinerary } from "@/lib/travel";
import { formatMoney } from "@/lib/money";

const dayColors = ["#e57c58", "#315b4c", "#4b78a8", "#8d5a91", "#bb8b28"];

function markerIcon(dayIndex: number, order: number): L.DivIcon {
  const color = dayColors[dayIndex % dayColors.length];
  return L.divIcon({
    className: "",
    html: `<span style="display:grid;place-items:center;width:30px;height:30px;border-radius:50%;background:${color};color:white;border:2px solid white;font-weight:700;box-shadow:0 2px 6px #0005">${order}</span>`,
    iconSize: [30, 30],
    iconAnchor: [15, 15],
  });
}

function FitBounds({ positions }: { positions: [number, number][] }) {
  const map = useMap();
  useEffect(() => {
    if (positions.length === 1) map.setView(positions[0], 12);
    if (positions.length > 1) {
      const bounds: LatLngBoundsExpression = positions;
      map.fitBounds(bounds, { padding: [32, 32] });
    }
  }, [map, positions]);
  return null;
}

export function TripMap({ itinerary, dayFilter }: { itinerary: Itinerary; dayFilter: number | null }) {
  const days = itinerary.days.filter((day) => dayFilter === null || day.day_number === dayFilter);
  const points = days.flatMap((day, dayIndex) =>
    day.items.flatMap((item, itemIndex) =>
      item.latitude !== undefined &&
      item.latitude !== null &&
      item.longitude !== undefined &&
      item.longitude !== null
        ? [{ dayNumber: day.day_number, dayIndex, itemIndex, item, point: [item.latitude, item.longitude] as [number, number] }]
        : [],
    ),
  );
  const positions = points.map((point) => point.point);
  return (
    <div className="grid gap-5 lg:grid-cols-[1fr_18rem]">
      <div className="h-[34rem] overflow-hidden rounded-2xl border border-ink/10">
        <MapContainer center={positions[0] ?? [20, 0]} zoom={2} className="h-full w-full">
          <TileLayer
            attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
            url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
          />
          <FitBounds positions={positions} />
          {days.map((day, dayIndex) => {
            const dayPoints = points.filter((point) => point.dayNumber === day.day_number);
            return (
              <span key={day.day_number}>
                {dayPoints.map((entry, order) => (
                  <Marker icon={markerIcon(dayIndex, order + 1)} key={entry.item.id ?? `${entry.item.title}-${entry.itemIndex}`} position={entry.point}>
                    <Popup>
                      <strong>{entry.item.title}</strong><br />
                      {entry.item.start_time ?? "Flexible"}<br />
                      {entry.item.estimated_cost !== undefined && entry.item.estimated_cost !== null
                        ? formatMoney(entry.item.estimated_cost, entry.item.currency ?? "USD")
                        : "Cost not provided"}
                    </Popup>
                  </Marker>
                ))}
                {dayPoints.length > 1 && <Polyline positions={dayPoints.map((item) => item.point)} pathOptions={{ color: dayColors[dayIndex % dayColors.length] }} />}
              </span>
            );
          })}
        </MapContainer>
      </div>
      <aside className="panel">
        <h2 className="font-semibold text-ink">Places without coordinates</h2>
        <ul className="mt-3 space-y-3 text-sm">
          {days.flatMap((day) =>
            day.items.filter((item) => item.latitude == null || item.longitude == null).map((item, index) => (
              <li className="rounded-lg bg-sand p-3" key={item.id ?? `${day.day_number}-${item.title}-${index}`}>
                <p className="font-medium text-ink">{item.title}</p>
                <p className="text-xs text-slate-500">Day {day.day_number} · {item.start_time ?? "Flexible"}</p>
              </li>
            )),
          )}
          {days.every((day) => day.items.every((item) => item.latitude != null && item.longitude != null)) && (
            <li className="text-slate-500">Every itinerary item has coordinates.</li>
          )}
        </ul>
      </aside>
    </div>
  );
}
