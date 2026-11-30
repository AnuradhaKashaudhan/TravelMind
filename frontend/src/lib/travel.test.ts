import { describe, expect, it } from "vitest";
import { parseBudget, parseItinerary } from "@/lib/travel";

describe("parseItinerary", () => {
  it("accepts null item IDs throughout a generated itinerary snapshot", () => {
    const makeDay = (day_number: number, itemCount: number) => ({
      day_number,
      date: `2027-01-${String(day_number).padStart(2, "0")}`,
      items: Array.from({ length: itemCount }, (_, index) => ({
        id: null,
        item_type: "activity",
        title: `Fake activity ${day_number}-${index + 1}`,
        description: null,
        start_time: index === 0 ? "10:00:00" : null,
        end_time: null,
        estimated_cost: null,
        currency: null,
        is_estimate: true,
        verified: true,
        tentative: false,
        latitude: null,
        longitude: null,
        place_id: null,
        metadata: null,
      })),
    });
    const itinerary = parseItinerary({
      days: [makeDay(1, 6), makeDay(2, 5), makeDay(3, 6)],
    });

    expect(itinerary.days.flatMap((day) => day.items)).toHaveLength(17);
    expect(itinerary.days.flatMap((day) => day.items).every((item) => item.id === null)).toBe(true);
    expect(itinerary.days[0].items[0].estimated_cost).toBeNull();
    expect(itinerary.days[0].items[0].latitude).toBeNull();
    expect(itinerary.days[0].items[0].metadata).toEqual({});
  });

  it("renders empty structures for a missing itinerary or budget snapshot", () => {
    expect(parseItinerary(null).days).toEqual([]);
    expect(parseBudget(null)).toMatchObject({
      currency: "USD",
      allocations: [],
      suggestions: [],
    });
  });
});
