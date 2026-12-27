const VERIFIED_TYPES = {
  parking: new Set(['official_location_and_satellite_confirmed', 'access_and_distance_confirmed']),
  vehicle_access: new Set(['official_property_rule', 'access_and_distance_confirmed']),
  unloading: new Set(['access_and_distance_confirmed']),
  toilet: new Set(['location_corroborated', 'access_and_distance_confirmed']),
};

function validSource(value) {
  if (typeof value !== 'string') return false;
  try { return new URL(value).protocol === 'https:'; } catch { return false; }
}

function cleanFact(fact) {
  if (!fact || !Object.hasOwn(VERIFIED_TYPES, fact.type) || !VERIFIED_TYPES[fact.type].has(fact.verification)) return null;
  if (typeof fact.name !== 'string' || !fact.name.trim()) return null;
  const sources = Array.isArray(fact.sources) ? fact.sources.filter(validSource).slice(0, 4) : [];
  if (!sources.length) return null;
  const result = { type: fact.type, name: fact.name.slice(0, 120), verification: fact.verification, sources };
  for (const field of ['address', 'operating_hours', 'fee_type', 'display_note', 'checked_at', 'scope']) {
    if (typeof fact[field] === 'string' && fact[field].trim()) result[field] = fact[field].slice(0, 300);
  }
  const location = fact.coordinates;
  if (location && Number.isFinite(location.lat) && Number.isFinite(location.lng) && Math.abs(location.lat) <= 90 && Math.abs(location.lng) <= 180) {
    result.coordinates = { lat: location.lat, lng: location.lng };
  }
  if (Number.isInteger(fact.parking_spaces) && fact.parking_spaces > 0) result.parking_spaces = fact.parking_spaces;
  if (fact.verification === 'access_and_distance_confirmed') {
    for (const field of ['carry_distance_m', 'walk_distance_m']) {
      if (Number.isFinite(fact[field]) && fact[field] >= 0) result[field] = Math.round(fact[field]);
    }
  }
  result.access_status = fact.access_status === 'prohibited_inside_managed_property' ? fact.access_status :
    (fact.verification === 'access_and_distance_confirmed' && fact.access_status === 'confirmed' ? 'confirmed' : 'unverified');
  return result;
}

export async function appendVerifiedLaunchFacilities(KV, places) {
  if (!places.some(place => place.cat === 'canoe')) return places;
  let inventory;
  try { inventory = JSON.parse((await KV.get('launch_facilities_v1', { cacheTtl: 300 })) || 'null'); } catch { return places; }
  if (!inventory || inventory.schema_version !== 1 || inventory.status !== 'published_verified_facts' || !inventory.places) return places;
  return places.map(place => {
    if (place.cat !== 'canoe' || !Object.hasOwn(inventory.places, place.id)) return place;
    const entry = inventory.places[place.id];
    const launch = entry?.launch_coordinates;
    if (!launch || entry.place_id !== place.id || launch.lat !== place.lat || launch.lng !== place.lng || !Array.isArray(entry.facts)) return place;
    const facts = entry.facts.map(cleanFact).filter(Boolean).slice(0, 8);
    return facts.length ? { ...place, facilities: facts } : place;
  });
}
