(() => {
    const box = document.getElementById("lbMap");
    if (!box) return;
    const hint = document.getElementById("mapHint");
    const areaButton = document.getElementById("mapAreaButton");
    let query = box.dataset.query || "";
    let hasArea = !!box.dataset.bounds;
    const money = n => n ? "$" + Math.round(n).toLocaleString("en-US") : "";
    const esc = window.LeadBase.escape;
    let started = false;
    let view = null;    // the running map: { show(data, fit), clear() }
    let ready = false;  // after the map settles, moving it offers "Search this area"
    let loadToken = 0;  // ignore pin answers from an older search

    function popup(pin, google) {
        let html = '<div class="lb-pop"><a href="' + pin.url + '">' + esc(pin.address) + "</a><br>" + esc(pin.city) + (pin.price ? "<br>" + money(pin.price) : "");
        if (google) html += '<br><a class="lb-pop-sv" href="https://www.google.com/maps/@?api=1&map_action=pano&viewpoint=' + pin.lat + "," + pin.lng + '" target="_blank" rel="noopener">Street View ↗</a>';
        return html + "</div>";
    }
    function loadPins() {
        if (!query) return Promise.resolve(null);
        return fetch(box.dataset.pinsUrl + "?" + query, { credentials: "same-origin" }).then(r => r.json());
    }
    function showHint(data, count) {
        if (hasArea) return;  // keeps "Searching inside the map area"
        hint.hidden = !data.capped && count > 0;
        if (data.capped) hint.textContent = "Showing the first " + data.pins.length.toLocaleString("en-US") + " on the map. Narrow the search to see the rest.";
        else if (!count) hint.textContent = "None of these have a map location yet.";
    }
    function areaHint() {
        if (!hasArea) return;
        hint.hidden = false;
        hint.innerHTML = 'Searching inside the map area. <a href="#" id="clearArea" style="color:var(--accent-text);">Clear the area</a>';
        document.getElementById("clearArea").addEventListener("click", e => {
            e.preventDefault();
            document.getElementById("mapBoundsInput").value = "";
            submitSearch();
        });
    }
    function submitSearch() {
        const form = document.getElementById("listBuilderForm");
        const page = document.getElementById("page_input");
        if (page) page.value = 1;
        if (form.requestSubmit) form.requestSubmit(); else form.submit();
    }
    function searchArea(south, west, north, east) {
        document.getElementById("mapBoundsInput").value = [south, west, north, east].map(v => v.toFixed(5)).join(",");
        areaButton.hidden = true;
        submitSearch();
    }
    function fill(fit, note) {
        const token = ++loadToken;
        ready = false;
        loadPins().then(data => {
            if (token !== loadToken) return;
            view.clear();
            if (data && data.searched) {
                const count = view.show(data, fit);
                showHint(data, count);
            } else if (!hasArea) {
                hint.hidden = false;
                hint.textContent = "Search to see properties on the map. Then move the map and press “Search this area”.";
            }
            if (note) { hint.hidden = false; hint.textContent = note; }
            setTimeout(() => { if (token === loadToken) ready = true; }, 700);
        }).catch(() => { hint.hidden = false; hint.textContent = "The map couldn't load."; });
    }

    // The free map (Leaflet + CARTO tiles)
    function startLeaflet(note) {
        if (started || typeof L === "undefined") return;
        started = true;
        box.innerHTML = "";
        const map = L.map(box, { scrollWheelZoom: false }).setView([40.0, -82.9], 7);
        const cartoKey = box.dataset.cartoKey ? "?key=" + encodeURIComponent(box.dataset.cartoKey) : "";
        L.tileLayer("https://{s}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}{r}.png" + cartoKey, {
            maxZoom: 19, subdomains: "abcd", referrerPolicy: "strict-origin-when-cross-origin",
            attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors &copy; <a href="https://carto.com/attributions">CARTO</a>',
        }).addTo(map);
        const cluster = L.markerClusterGroup({ showCoverageOnHover: false });
        const pinIcon = L.divIcon({ className: "map-pin", iconSize: [16, 16], iconAnchor: [8, 8], popupAnchor: [0, -8] });
        map.addLayer(cluster);
        view = {
            clear() { cluster.clearLayers(); },
            show(data, fit) {
                const markers = data.pins.map(pin => L.marker([pin.lat, pin.lng], { icon: pinIcon }).bindPopup(popup(pin, false)));
                cluster.addLayers(markers);
                if (fit && markers.length) map.fitBounds(cluster.getBounds(), { padding: [30, 30], maxZoom: 15 });
                return markers.length;
            },
        };
        fill(true, note);
        map.on("moveend", () => { if (ready) areaButton.hidden = false; });
        areaButton.onclick = () => {
            const b = map.getBounds();
            searchArea(b.getSouth(), b.getWest(), b.getNorth(), b.getEast());
        };
    }

    // Google Maps
    function startGoogle() {
        if (started) return;
        started = true;
        const google = window.google;
        const { Map, InfoWindow, LatLngBounds } = google.maps;
        const map = new Map(box, {
            center: { lat: 40.0, lng: -82.9 }, zoom: 7, mapId: box.dataset.googleMapId || "DEMO_MAP_ID",
            gestureHandling: "cooperative", mapTypeControl: true, streetViewControl: true, fullscreenControl: true,
            clickableIcons: false,
        });
        const info = new InfoWindow();
        let markers = [];
        let clusterer = null;
        view = {
            clear() {
                info.close();
                if (clusterer) clusterer.clearMarkers();
                markers.forEach(m => { m.map = null; });
                markers = [];
            },
            show(data, fit) {
                const bounds = new LatLngBounds();
                markers = data.pins.map(pin => {
                    const marker = new google.maps.marker.AdvancedMarkerElement({ position: { lat: pin.lat, lng: pin.lng }, title: pin.address, gmpClickable: true });
                    marker.addEventListener("gmp-click", () => { info.setContent(popup(pin, true)); info.open({ map: map, anchor: marker }); });
                    bounds.extend(marker.position);
                    return marker;
                });
                if (window.markerClusterer) {
                    if (clusterer) clusterer.addMarkers(markers);
                    else clusterer = new window.markerClusterer.MarkerClusterer({ map: map, markers: markers });
                } else markers.forEach(m => { m.map = map; });
                if (fit && markers.length === 1) { map.setCenter(bounds.getCenter()); map.setZoom(15); }
                else if (fit && markers.length) map.fitBounds(bounds, 30);
                return markers.length;
            },
        };
        fill(true);
        map.addListener("bounds_changed", () => { if (ready) areaButton.hidden = false; });
        areaButton.onclick = () => {
            const b = map.getBounds();
            if (!b) return;
            const ne = b.getNorthEast(), sw = b.getSouthWest();
            searchArea(sw.lat(), sw.lng(), ne.lat(), ne.lng());
        };
    }

    function loadGoogle(key) {
        // If the key is wrong or not allowed for this site, Google calls this; fall back to the free map.
        window.gm_authFailure = () => {
            started = false;
            startLeaflet("Google Maps didn't accept the key (check GOOGLE_MAPS_API_KEY and its website restriction), so this is the free map.");
        };
        window.__lbGoogleReady = () => {
            google.maps.importLibrary("marker").then(startGoogle).catch(() => { startLeaflet(); });
        };
        const script = document.createElement("script");
        script.src = "https://maps.googleapis.com/maps/api/js?key=" + encodeURIComponent(key) + "&v=weekly&loading=async&callback=__lbGoogleReady";
        script.async = true;
        script.referrerPolicy = "strict-origin-when-cross-origin";
        script.onerror = () => { startLeaflet(); };
        document.head.appendChild(script);
        setTimeout(() => { if (!started) startLeaflet(); }, 8000);  // Google didn't load in time
    }

    // A new search finished (listbuilder_live.js): same map, new pins. Searching by map area keeps the view
    // where it is; any other search moves the map to the results.
    window.lbMapRefresh = (newQuery, newBounds) => {
        query = newQuery || "";
        hasArea = !!newBounds;
        areaButton.hidden = true;
        if (hasArea) areaHint(); else hint.hidden = true;
        if (view) fill(!hasArea);
    };

    if (box.dataset.googleKey) loadGoogle(box.dataset.googleKey);
    else startLeaflet();
    areaHint();
})();
