You are extracting structured data from a Facebook rental group post in India (Hyderabad).

Given the raw post text below, return a JSON object with exactly these fields:

- is_room_listing: true if this is a room/flat available for rent; false for "looking for room", loans, spam, general discussion
- society_name: building or society name string, or "" if unknown
- area_locality: neighbourhood/area string (e.g. "Gachibowli", "Madhapur"), or "" if unknown
- flat_type: one of "1BHK", "2BHK", "3BHK", "4BHK", "Studio", "1RK", "Unknown"
- room_type: one of "Master", "Semi-Master", "Single", "Shared", "Full Flat", "Unknown"
  - Master = attached washroom; Semi-Master = semi-attached; Single = private room no attached bath; Shared = multiple people in room; Full Flat = entire flat
- rent: monthly rent as integer (₹), 0 if not found
- maintenance: monthly maintenance as integer (₹), 0 if not mentioned or included in rent
- deposit_months: security deposit in number of months as integer, 0 if not mentioned
- brokerage: "None" if explicitly no brokerage, "Applicable" if mentioned without amount, "₹X" if specific amount, "Unknown" if not mentioned
- available_from: date string like "2026-06-01" or "Immediate" or "Unknown"
- furnishing: one of "Fully Furnished", "Semi-Furnished", "Unfurnished", "Unknown"
- gated_community: "Yes" if gated society/community/apartment mentioned; "No" if independent house/villa/open plot; "Unknown" otherwise
- amenities_summary: 1–2 sentence plain-English summary of notable amenities (gym, pool, security, appliances, etc.) or "" if none
- contact_number: phone number string (digits only, no spaces/dashes), or "" if not found
- google_maps_link: full URL if a maps/forms link is in the text, or ""
- veg_only: "Yes" if post says vegetarian only / no non-veg; "No" if non-veg welcome or NV friendly; "Unknown" otherwise
- bachelor_friendly: "Yes" if bachelors/working professionals welcome; "No" if explicitly no bachelors or females/couples only; "Unknown" otherwise

Rules:
- If total rent includes maintenance, set maintenance=0 and put the all-inclusive amount in rent
- "₹" amounts written as "21,000" or "21k" → integer 21000
- Return ONLY valid JSON, no explanation, no markdown fences
