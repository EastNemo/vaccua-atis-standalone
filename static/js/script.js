document.addEventListener("DOMContentLoaded", init);

let activeAirport = null;
let activeApproach = null;
let activeRunway = null;

let selectedAirport = null;
let selectedApproach = null;
let selectedRunwayIdent = null;
let selectedRunwayCondition = "dry";
let selectedAtisLetter = "";
let selectedInfoLine = "";

let airportInformationTimer = null;
let previewDebounceTimer = null;
let previewRequestId = 0;
let airportInfoRequestId = 0;

const CONTROL_HEARTBEAT_MS = 25000;
const CONTROL_IDLE_TIMEOUT_MS = 10 * 60 * 1000;
const CONTROL_IDLE_WARNING_MS = 9 * 60 * 1000;
const CONTROL_IDLE_CHECK_MS = 1000;
const CONTROLLER_SESSION_KEY = "atis-controller-session-id";
const CONTROL_TOKEN_PREFIX = "atis-control-token:";

let controllerSessionId = getOrCreateControllerSessionId();
let controlToken = null;
let controlStatus = {
    controlled: false,
    controlled_by_you: false,
    expires_at: null,
    seconds_remaining: 0
};
let controlHeartbeatTimer = null;
let controlIdleTimer = null;
let lastControlActivityAt = null;
let controlIdleWarningActive = false;
let controlIdleReleaseInProgress = false;
let idleReleaseNoticeAirport = null;
let configurationRevision = 0;
let sharedConfiguration = null;
let configurationWriteChain = Promise.resolve();


function init(){
    const approachButtons = document.getElementsByClassName("approach-button");
    const airportButtons = document.getElementsByClassName("airport-button");

    activateButtons(approachButtons);
    activateButtons(airportButtons);

    const letterInputField = document.getElementById("atis-letter");
    letterInputField.addEventListener("input", () => {
        editLetter(letterInputField.value);
    });

    const infoLine = document.getElementById("info-line");
    infoLine.addEventListener("input", () => {
        editInfoLine(infoLine.value);
    });

    const copyBtn = document.getElementById("copy-link");
    copyBtn.addEventListener("click", copyUrlToClipboard);

    const copyAtisBtn = document.getElementById("copy-atis");
    if (copyAtisBtn){
        copyAtisBtn.addEventListener("click", copyAtisToClipboard);
    }

    const resetBtn = document.getElementById("reset-button");
    resetBtn.addEventListener("click", async () => {
        if (selectedAirport && controlStatus.controlled_by_you){
            await clearActiveAtisConfiguration(selectedAirport);
            await releaseAirportControl(selectedAirport, false);
        }
        window.location.reload();
    });

    const revertRecommendedBtn = document.getElementById("revert-recommended");
    if (revertRecommendedBtn){
        revertRecommendedBtn.addEventListener("click", revertToRecommendedConfiguration);
    }

    const controlButton = document.getElementById("atis-control-button");
    if (controlButton){
        controlButton.addEventListener("click", async () => {
            if (!selectedAirport){
                return;
            }

            if (controlStatus.controlled_by_you){
                await releaseAirportControl(selectedAirport);
            }
            else if (!controlStatus.controlled){
                await takeAirportControl(selectedAirport);
            }
        });
    }

    const keepControlButton = document.getElementById("atis-keep-control-button");
    if (keepControlButton){
        keepControlButton.addEventListener("click", keepAirportControlActive);
    }

    document.addEventListener("visibilitychange", () => {
        if (!document.hidden){
            checkControlIdleState();
        }
    });
    window.addEventListener("focus", checkControlIdleState);

    const runwayCondition = document.getElementById("runway-condition");
    if (runwayCondition){
        runwayCondition.value = selectedRunwayCondition;
        runwayCondition.addEventListener("change", () => {
            editRunwayCondition(runwayCondition.value);
        });
    }

    updateApproachButtonAvailability(null);
    renderControlStatus();
    setEditingEnabled(false);
    updateDynamicAtis();
    updateTime();
    setInterval(updateTime, 1000);
}


// Button activation helper
function activateButtons(buttons){
    for (const button of buttons) {
        button.addEventListener("click", () => {
            if (button.classList.contains("approach-button")){
                editApproach(
                    button.getAttribute("data-approach").toLowerCase()
                );
            }
            else if (button.classList.contains("airport-button")){
                editAirport(
                    button.getAttribute("data-approach").toUpperCase()
                );
            }
            else{
                console.log("Button type not found...");
            }
        });
    }
}


// Updating time
function updateTime(){
    updateUTC();
    updateLocal();
}


function updateUTC() {
    const now = new Date();

    document.getElementById("utc-clock").textContent =
        "ZULU: " +
        now.toLocaleTimeString("en-GB", {
            timeZone: "UTC",
            hour12: false
        });
}


function updateLocal(){
    const now = new Date();

    document.getElementById("local-clock").textContent =
        "Local: " +
        now.toLocaleTimeString("en-GB", {
            timeZone: "Europe/Kyiv",
            hour12: false
        });
}


// Airport selection controls the server-side active ATIS configuration.
// The EuroScope URL itself intentionally remains untouched.
async function editAirport(airport){
    const re = /^[A-Z]{4}$/;

    if (!re.test(airport)){
        return;
    }

    // Deselecting or moving to another airport releases only the edit lease.
    // The shared ATIS itself remains on the server for EuroScope and viewers.
    if (selectedAirport === airport){
        if (controlStatus.controlled_by_you){
            await releaseAirportControl(selectedAirport, false);
        }

        removeActiveButton("approach");
        removeActiveButton("airport");
        hideAirportInformation();
        updateDynamicAtis();
        return;
    }

    if (selectedAirport && controlStatus.controlled_by_you){
        await releaseAirportControl(selectedAirport, false);
    }

    console.log("Portal airport selected: " + airport);

    selectedAirport = airport;
    selectedRunwayIdent = null;
    selectedApproach = null;
    selectedAtisLetter = "";
    selectedInfoLine = "";
    selectedRunwayCondition = "dry";
    activeRunway = null;
    configurationRevision = 0;
    sharedConfiguration = null;
    controlToken = getStoredControlToken(airport);
    controlStatus = {
        controlled: false,
        controlled_by_you: false,
        expires_at: null,
        seconds_remaining: 0
    };

    document.getElementById("atis-letter").value = "";
    document.getElementById("info-line").value = "";

    removeActiveButton("approach");
    removeActiveButton("airport");
    addActiveAirport(airport);
    renderControlStatus();
    setEditingEnabled(false);
    await loadAirportInformation(airport);
}


function addActiveAirport(airport){
    const airportButtons =
        document.getElementsByClassName("airport-button");

    for (const button of airportButtons){
        if (
            button.getAttribute("data-approach").toUpperCase()
            === airport.toUpperCase()
        ){
            console.log("Active airport: " + airport);

            activeAirport = button;
            activeAirport.classList.add("active");
            return;
        }
    }
}


// Airport information API
async function loadAirportInformation(airport){
    if (!airport || selectedAirport !== airport){
        return;
    }

    const requestId = ++airportInfoRequestId;
    const operations = document.getElementById("airport-operations");
    const details = document.getElementById("runway-details");

    operations.hidden = false;

    if (!details.dataset.loaded){
        details.innerHTML = '<span class="runway-details-placeholder">Loading airport information...</span>';
    }

    const queryParameters = new URLSearchParams();
    queryParameters.set("rwycond", selectedRunwayCondition || "dry");
    const query = `?${queryParameters.toString()}`;

    try {
        const response = await fetch(
            `/api/airports/${airport}/approaches/${query}`,
            { headers: controlRequestHeaders(false) }
        );
        const data = await response.json();

        if (requestId !== airportInfoRequestId){
            return;
        }

        if (!response.ok || data.status !== "ok"){
            throw new Error(data.message || "Airport information is not available");
        }

        displayAirportInformation(data);
        details.dataset.loaded = "true";
        startAirportInformationRefresh();
        updateDynamicAtis();
    }
    catch (error){
        if (requestId !== airportInfoRequestId){
            return;
        }

        console.error("Airport information request failed:", error);
        document.getElementById("runway-buttons").innerHTML = "";
        details.innerHTML = '<span class="runway-details-error">Airport information could not be loaded.</span>';
        updateDynamicAtis();
    }
}


function startAirportInformationRefresh(){
    if (airportInformationTimer !== null){
        return;
    }

    // Refreshes only our Flask API. Third-party weather is still owned by the
    // server-side 30-minute WeatherService refresh cycle.
    airportInformationTimer = setInterval(() => {
        if (selectedAirport){
            loadAirportInformation(selectedAirport);
        }
    }, 15000);
}


function stopAirportInformationRefresh(){
    if (airportInformationTimer !== null){
        clearInterval(airportInformationTimer);
        airportInformationTimer = null;
    }
}


function displayAirportInformation(data){
    const airport = data.airport;
    const automaticRecommendation = data.automatic_recommendation || data.recommendation || {};
    const activeConfiguration = data.active_configuration || data.recommendation || {};
    const weather = data.weather || {};
    const cache = weather.cache || {};

    configurationRevision = Number.isInteger(data.configuration_revision)
        ? data.configuration_revision
        : 0;
    sharedConfiguration = data.shared_configuration || null;
    controlStatus = data.control || {
        controlled: false,
        controlled_by_you: false,
        expires_at: null,
        seconds_remaining: 0
    };

    if (!controlStatus.controlled_by_you && controlToken){
        forgetControlToken(airport.icao);
        controlToken = null;
        stopControlHeartbeat();
        stopControlIdleTracking();
    }
    else if (controlStatus.controlled_by_you){
        startControlHeartbeat();
        startControlIdleTracking();
    }

    applySharedConfiguration(sharedConfiguration);
    renderControlStatus();

    document.getElementById("airport-operations-title").textContent =
        `${airport.icao} · ${airport.name}`;

    document.getElementById("airport-operations-subtitle").textContent =
        airport.municipality || "";

    const runwayConditionControl = document.getElementById("runway-condition-control");
    const runwayCondition = document.getElementById("runway-condition");

    if (runwayConditionControl){
        runwayConditionControl.hidden = airport.icao !== "UKBB";
    }

    if (runwayCondition){
        runwayCondition.value = selectedRunwayCondition;
    }

    const metarElement = document.getElementById("airport-cached-metar");
    const weatherMeta = document.getElementById("airport-weather-meta");

    if (weather.metar){
        metarElement.textContent = weather.metar;

        const age = formatCacheAge(cache.age_seconds);
        const sourceTime = cache.source_observation_time
            ? ` · source ${cache.source_observation_time}Z`
            : "";
        const errorText = cache.last_error
            ? " · latest refresh failed, previous cache retained"
            : "";

        weatherMeta.textContent = `Cached ${age} ago${sourceTime}${errorText}`;
    }
    else{
        metarElement.textContent = "METAR cache is warming up...";
        weatherMeta.textContent = cache.last_error
            ? `Last refresh error: ${cache.last_error}`
            : "The background weather service has not cached this airport yet.";
    }

    const recommendedRunway = document.getElementById("recommended-runway");
    const recommendationReason = document.getElementById("recommendation-reason");

    if (automaticRecommendation.runway){
        recommendedRunway.textContent = `RWY ${automaticRecommendation.runway}`;

        if (automaticRecommendation.approach){
            recommendedRunway.textContent += ` · ${automaticRecommendation.approach}`;
        }

        recommendationReason.textContent =
            automaticRecommendation.reasons && automaticRecommendation.reasons.length > 0
                ? automaticRecommendation.reasons.join(" · ")
                : "No recommendation details available.";
    }
    else{
        recommendedRunway.textContent = "No automatic runway recommendation";
        recommendationReason.textContent =
            automaticRecommendation.reasons && automaticRecommendation.reasons.length > 0
                ? automaticRecommendation.reasons.join(" · ")
                : "Runway selection requires controller judgement.";
    }

    createRunwayButtons(
        data.runways || [],
        automaticRecommendation,
        activeConfiguration
    );

    const approachSelectionCleared = updateApproachButtonAvailability(data);
    if (approachSelectionCleared){
        selectedApproach = null;
    }

    removeActiveButton("approach");
    if (selectedApproach){
        addActiveApproach(selectedApproach);
    }

    displayActiveConfiguration(activeConfiguration);
    setEditingEnabled(controlStatus.controlled_by_you);
    updateRevertButtonState();
}


function displayActiveConfiguration(activeConfiguration){
    const value = document.getElementById("active-configuration");
    const reason = document.getElementById("active-configuration-reason");

    if (!value || !reason){
        return;
    }

    if (!activeConfiguration || !activeConfiguration.runway){
        value.textContent = "No active runway configuration";
        reason.textContent =
            "Select a runway when the automatic logic cannot determine a single configuration.";
        return;
    }

    value.textContent = `RWY ${activeConfiguration.runway}`;

    if (activeConfiguration.approach){
        value.textContent += ` · ${activeConfiguration.approach}`;
    }

    let message;

    if (activeConfiguration.based_on === "manual"){
        message = "Controller runway override is active. This configuration is used by both Dynamic ATIS and EuroScope.";
    }
    else if (activeConfiguration.requested_approach){
        message = "Automatic runway selection with a controller-selected approach. This configuration is used by both Dynamic ATIS and EuroScope.";
    }
    else{
        message = "Following the automatic recommendation. This configuration is used by both Dynamic ATIS and EuroScope.";
    }

    if (activeConfiguration.lvp_in_effect){
        message += " Low visibility procedures are in effect.";
    }

    reason.textContent = message;
}


function createRunwayButtons(runways, automaticRecommendation, activeConfiguration){
    const runwayButtons = document.getElementById("runway-buttons");
    runwayButtons.innerHTML = "";
    activeRunway = null;

    if (runways.length === 0){
        runwayButtons.innerHTML =
            '<span class="runway-details-placeholder">No runway information is available in the database.</span>';
        return;
    }

    const recommendedRunways = automaticRecommendation.runways || [];
    const recommendationBasis = automaticRecommendation.based_on || "none";

    let runwayToRestore = null;
    let buttonToRestore = null;
    let automaticActiveRunway = null;

    for (const runway of runways){
        const button = document.createElement("button");

        button.type = "button";
        button.classList.add("runway-button");
        button.textContent = runway.ident;
        button.disabled = !controlStatus.controlled_by_you;

        runway.automatic_recommended = recommendedRunways.includes(runway.ident);
        runway.automatic_recommendation_basis = runway.automatic_recommended
            ? recommendationBasis
            : null;

        if (runway.automatic_recommended){
            button.classList.add("recommended");
            button.title = recommendationLabel(recommendationBasis);
        }

        button.addEventListener("click", () => {
            selectRunway(button, runway);
        });

        runwayButtons.appendChild(button);

        if (selectedRunwayIdent === runway.ident){
            runwayToRestore = runway;
            buttonToRestore = button;
        }

        if (
            !selectedRunwayIdent &&
            activeConfiguration &&
            Array.isArray(activeConfiguration.runways) &&
            activeConfiguration.runways.length === 1 &&
            activeConfiguration.runways[0] === runway.ident
        ){
            automaticActiveRunway = runway;
        }
    }

    if (runwayToRestore && buttonToRestore){
        restoreRunwaySelection(buttonToRestore, runwayToRestore);
    }
    else if (automaticActiveRunway){
        displayRunwayDetails(automaticActiveRunway, "Active runway");
    }
    else{
        document.getElementById("runway-details").innerHTML =
            '<span class="runway-details-placeholder">Select a runway to see available approach procedures and wind components.</span>';
    }
}


function restoreRunwaySelection(button, runway){
    if (activeRunway){
        activeRunway.classList.remove("active");
    }

    activeRunway = button;
    activeRunway.classList.add("active");
    selectedRunwayIdent = runway.ident;
    displayRunwayDetails(runway, "Controller-selected runway");
}


function selectRunway(button, runway){
    if (!controlStatus.controlled_by_you){
        return;
    }

    registerControlActivity();

    if (
        selectedRunwayIdent &&
        selectedRunwayIdent.toUpperCase() === runway.ident.toUpperCase()
    ){
        if (activeRunway){
            activeRunway.classList.remove("active");
        }

        activeRunway = null;
        selectedRunwayIdent = null;
        queueConfigurationCommit();
        return;
    }

    restoreRunwaySelection(button, runway);
    updateRevertButtonState();
    queueConfigurationCommit();
}


function recommendationLabel(basis){
    if (basis === "manual") return "Controller selected";
    if (basis === "preferential") return "Preferential runway";
    if (basis === "lvp") return "Low visibility runway";
    if (basis === "wind") return "Wind favoured";
    return "Recommended";
}


function displayRunwayDetails(runway, contextLabel="Selected runway"){
    const details = document.getElementById("runway-details");

    let windDetails = "";
    if (runway.wind){
        windDetails = `
            <div class="runway-wind-grid">
                <div><span>Headwind</span><strong> ${runway.wind.headwind} m/s</strong></div>
                <div><span>Crosswind</span><strong> ${runway.wind.crosswind} m/s</strong></div>
                <div><span>Tailwind</span><strong> ${runway.wind.tailwind} m/s</strong></div>
                <div><span>Wind angle</span><strong> ${runway.wind.angle_difference}°</strong></div>
            </div>
        `;
    }

    const recommendedLabel = runway.automatic_recommended
        ? `<span class="runway-recommended-label">${recommendationLabel(runway.automatic_recommendation_basis)}</span>`
        : "";

    details.innerHTML = `
        <div class="runway-details-header">
            <div>
                <span class="operations-kicker">${contextLabel}</span>
                <div class="runway-ident">RWY ${runway.ident}</div>
                ${recommendedLabel}
            </div>
            <div class="runway-heading">${formatHeading(runway.heading)}°</div>
        </div>

        ${windDetails}
    `;
}


function updateApproachButtonAvailability(data){
    const buttons = document.getElementsByClassName("approach-button");
    const note = document.getElementById("approach-availability-note");
    const allowed = new Set();

    // Visual remains available before an airport is selected. Once an airport
    // is selected it is hidden automatically while LVP is active.
    let visualAllowed = true;
    let activeRunwayIdent = null;
    let activeRunway = null;

    if (data && data.airport){
        const automaticRecommendation = data.automatic_recommendation || data.recommendation || {};
        const activeConfiguration = data.active_configuration || data.recommendation || {};

        visualAllowed = !automaticRecommendation.lvp_in_effect;

        if (selectedRunwayIdent){
            activeRunwayIdent = selectedRunwayIdent;
        }
        else if (
            Array.isArray(activeConfiguration.runways) &&
            activeConfiguration.runways.length === 1
        ){
            activeRunwayIdent = activeConfiguration.runways[0];
        }

        if (activeRunwayIdent){
            activeRunway = (data.runways || []).find(
                runway => runway.ident === activeRunwayIdent
            ) || null;
        }

        if (activeRunway){
            if (activeRunway.approaches && activeRunway.approaches.ils){
                allowed.add("ils");
            }
            if (activeRunway.approaches && activeRunway.approaches.vor){
                allowed.add("vor");
            }
            if (activeRunway.approaches && activeRunway.approaches.ndb){
                allowed.add("ndb");
            }

            // Keep the existing UKBB parallel-ILS behavior, but only expose the
            // button when the active runway can actually participate in it.
            if (
                data.airport.icao === "UKBB" &&
                activeRunway.approaches &&
                activeRunway.approaches.ils &&
                ["36R", "36L", "18L", "18R"].includes(activeRunway.ident)
            ){
                allowed.add("parallel");
            }

            if (note){
                note.textContent = visualAllowed
                    ? `Showing approaches available for active RWY ${activeRunway.ident}. Visual remains available when conditions permit.`
                    : `Showing approaches available for active RWY ${activeRunway.ident}. Visual is unavailable while LVP is in effect.`;
            }
        }
        else if (note){
            note.textContent = visualAllowed
                ? "No single active runway is available. Select a runway to see its instrument approaches."
                : "No single active runway is available. Visual is unavailable while LVP is in effect.";
        }
    }
    else if (note){
        note.textContent = "Select an airport to see approaches available for the active runway.";
    }

    if (visualAllowed){
        allowed.add("visual");
    }

    for (const button of buttons){
        const approach = button.getAttribute("data-approach").toLowerCase();
        button.hidden = !allowed.has(approach);
        button.disabled = !controlStatus.controlled_by_you;
    }

    // An approach choice belongs to a runway. If the controller changes to a
    // runway where that procedure is not available, silently clear the stale
    // selection rather than showing a contradictory ATIS control state.
    if (selectedApproach && !allowed.has(selectedApproach)){
        selectedApproach = null;
        removeActiveButton("approach");
        return true;
    }

    return false;
}


function formatHeading(heading){
    if (heading === null || heading === undefined){
        return "---";
    }

    return String(Math.round(heading)).padStart(3, "0");
}


function formatCacheAge(ageSeconds){
    if (ageSeconds === null || ageSeconds === undefined){
        return "unknown time";
    }

    if (ageSeconds < 60){
        return `${ageSeconds}s`;
    }

    return `${Math.floor(ageSeconds / 60)}m`;
}


function hideAirportInformation(){
    const operations = document.getElementById("airport-operations");

    airportInfoRequestId += 1;
    operations.hidden = true;
    activeRunway = null;
    selectedAirport = null;
    selectedRunwayIdent = null;
    selectedApproach = null;
    selectedAtisLetter = "";
    selectedInfoLine = "";
    sharedConfiguration = null;
    configurationRevision = 0;
    controlToken = null;
    controlStatus = {
        controlled: false,
        controlled_by_you: false,
        expires_at: null,
        seconds_remaining: 0
    };
    stopAirportInformationRefresh();
    stopControlHeartbeat();
    stopControlIdleTracking();

    const runwayConditionControl = document.getElementById("runway-condition-control");
    if (runwayConditionControl){
        runwayConditionControl.hidden = true;
    }

    document.getElementById("runway-buttons").innerHTML = "";
    document.getElementById("runway-details").innerHTML =
        '<span class="runway-details-placeholder">Select an airport to see runway information.</span>';

    document.getElementById("atis-letter").value = "";
    document.getElementById("info-line").value = "";

    const activeValue = document.getElementById("active-configuration");
    const activeReason = document.getElementById("active-configuration-reason");
    if (activeValue) activeValue.textContent = "—";
    if (activeReason){
        activeReason.textContent =
            "The active configuration follows the recommendation until the controller overrides it.";
    }

    renderControlStatus();
    setEditingEnabled(false);
    updateRevertButtonState();
    updateApproachButtonAvailability(null);
}


// Runway condition used by UKBB preferential-runway tailwind limits
function editRunwayCondition(condition){
    if (!controlStatus.controlled_by_you){
        return;
    }

    registerControlActivity();

    condition = condition.toLowerCase();

    if (!["dry", "wet", "contaminated"].includes(condition)){
        return;
    }

    selectedRunwayCondition = condition;
    queueConfigurationCommit();
}


// Approach selection is stored server-side and affects both preview and EuroScope.
function editApproach(approachType){
    if (!controlStatus.controlled_by_you){
        return;
    }

    registerControlActivity();

    approachType = approachType.toLowerCase();

    if (
        selectedApproach &&
        selectedApproach.toLowerCase() === approachType
    ){
        selectedApproach = null;
        removeActiveButton("approach");
    }
    else{
        selectedApproach = approachType;
        removeActiveButton("approach");
        addActiveApproach(approachType);
    }

    updateRevertButtonState();
    queueConfigurationCommit();
}


function addActiveApproach(approach){
    const approachButtons =
        document.getElementsByClassName("approach-button");

    for (const button of approachButtons){
        if (
            button.getAttribute("data-approach").toLowerCase()
            === approach.toLowerCase()
        ){
            console.log("Active approach: " + approach);

            activeApproach = button;
            activeApproach.classList.add("active");
            return;
        }
    }
}


function removeActiveButton(type){
    if (type === "airport"){
        if (activeAirport){
            activeAirport.classList.remove("active");
            activeAirport = null;
        }
    }
    else if (type === "approach"){
        if (activeApproach){
            activeApproach.classList.remove("active");
            activeApproach = null;
        }
    }
}


// A selected ATIS letter is stored server-side. When present it also
// overrides EuroScope's incoming $atiscode so both outputs stay identical.
function editLetter(letter){
    const input = document.getElementById("atis-letter");

    if (!controlStatus.controlled_by_you){
        input.value = selectedAtisLetter;
        return;
    }

    registerControlActivity();
    letter = (letter || "").trim();

    if (letter === ""){
        selectedAtisLetter = "";
        queueConfigurationCommit();
        return;
    }

    const normalized = letter.charAt(0).toUpperCase();

    if (!/^[A-Z]$/.test(normalized)){
        input.value = "";
        selectedAtisLetter = "";
        queueConfigurationCommit();
        return;
    }

    input.value = normalized;
    selectedAtisLetter = normalized;
    queueConfigurationCommit();
}


// Info line is stored server-side and shared by preview and EuroScope.
function editInfoLine(infoline){
    const input = document.getElementById("info-line");

    if (!controlStatus.controlled_by_you){
        input.value = selectedInfoLine;
        return;
    }

    registerControlActivity();

    // Keep exactly what the controller is typing locally.
    // Do not trim here, otherwise a trailing space disappears
    // before the next word can be entered.
    selectedInfoLine = infoline;

    if (previewDebounceTimer !== null){
        clearTimeout(previewDebounceTimer);
    }

    previewDebounceTimer = setTimeout(() => {
        queueConfigurationCommit();
    }, 250);
}


// Shared portal -> server ATIS state and single-controller lease management
function getOrCreateControllerSessionId(){
    let id = sessionStorage.getItem(CONTROLLER_SESSION_KEY);

    if (!id){
        id = (crypto && crypto.randomUUID)
            ? crypto.randomUUID()
            : `controller-${Date.now()}-${Math.random().toString(16).slice(2)}`;
        sessionStorage.setItem(CONTROLLER_SESSION_KEY, id);
    }

    return id;
}


function controlTokenKey(airport){
    return `${CONTROL_TOKEN_PREFIX}${airport}`;
}


function getStoredControlToken(airport){
    return airport ? sessionStorage.getItem(controlTokenKey(airport)) : null;
}


function rememberControlToken(airport, token){
    if (airport && token){
        sessionStorage.setItem(controlTokenKey(airport), token);
    }
}


function forgetControlToken(airport){
    if (airport){
        sessionStorage.removeItem(controlTokenKey(airport));
    }
}


function controlRequestHeaders(includeJson=false){
    const headers = new Headers();

    if (includeJson){
        headers.set("Content-Type", "application/json");
    }

    headers.set("X-ATIS-Controller-ID", controllerSessionId);

    if (controlToken){
        headers.set("X-ATIS-Control-Token", controlToken);
    }

    return headers;
}


function applySharedConfiguration(configuration){
    sharedConfiguration = configuration || null;

    const letterInput = document.getElementById("atis-letter");
    const infoInput = document.getElementById("info-line");
    const conditionInput = document.getElementById("runway-condition");

    const editingInfoLine =
        infoInput &&
        document.activeElement === infoInput &&
        controlStatus.controlled_by_you;

    if (configuration){
        selectedRunwayIdent = configuration.runway || null;
        selectedApproach = configuration.approach || null;
        selectedRunwayCondition =
            (configuration.runway_condition || "dry").toLowerCase();
        selectedAtisLetter = configuration.code || "";

        /*
         * Do not overwrite the controller's local text while
         * they are actively typing in the Info line.
         */
        if (!editingInfoLine){
            selectedInfoLine = configuration.info || "";
        }
    }
    else{
        selectedRunwayIdent = null;
        selectedApproach = null;
        selectedRunwayCondition = "dry";
        selectedAtisLetter = "";

        if (!editingInfoLine){
            selectedInfoLine = "";
        }
    }

    if (letterInput){
        letterInput.value = selectedAtisLetter;
    }

    if (infoInput && !editingInfoLine){
        infoInput.value = selectedInfoLine;
    }

    if (conditionInput){
        conditionInput.value = selectedRunwayCondition;
    }
}


function setEditingEnabled(enabled){
    const ids = [
        "atis-letter",
        "info-line",
        "runway-condition",
        "reset-button"
    ];

    for (const id of ids){
        const element = document.getElementById(id);
        if (element){
            element.disabled = !enabled;
        }
    }

    for (const button of document.getElementsByClassName("runway-button")){
        button.disabled = !enabled;
    }

    for (const button of document.getElementsByClassName("approach-button")){
        button.disabled = !enabled;
    }

    updateRevertButtonState();
}


function formatIdleRemaining(milliseconds){
    const seconds = Math.max(0, Math.ceil(milliseconds / 1000));
    const minutesPart = Math.floor(seconds / 60);
    const secondsPart = seconds % 60;

    if (minutesPart > 0){
        return `${minutesPart}m ${String(secondsPart).padStart(2, "0")}s`;
    }

    return `${secondsPart}s`;
}


function renderControlStatus(){
    const status = document.getElementById("atis-control-status");
    const detail = document.getElementById("atis-control-detail");
    const button = document.getElementById("atis-control-button");
    const keepButton = document.getElementById("atis-keep-control-button");

    if (!status || !detail || !button){
        return;
    }

    if (keepButton){
        keepButton.hidden = true;
        keepButton.disabled = false;
    }

    status.classList.remove("owned", "busy", "available");

    if (!selectedAirport){
        status.textContent = "No airport selected";
        detail.textContent = "Select an airport to view or take control of its shared ATIS.";
        button.textContent = "Take control";
        button.disabled = true;
        return;
    }

    if (controlStatus.controlled_by_you){
        status.textContent = `You control ${selectedAirport} ATIS`;
        status.classList.add("owned");

        if (controlIdleWarningActive && lastControlActivityAt !== null){
            const remaining = Math.max(
                0,
                effectiveIdleTimeoutMs() - (Date.now() - lastControlActivityAt)
            );

            detail.textContent =
                `No ATIS editing activity has been detected recently. ` +
                `Control will be released in ${formatIdleRemaining(remaining)} ` +
                `unless you edit the ATIS or press Keep control.`;

            if (keepButton){
                keepButton.hidden = false;
            }
        }
        else{
            detail.textContent =
                "Editing is enabled. Control is released automatically after " +
                "10 minutes without ATIS editing activity.";
        }

        button.textContent = "Release control";
        button.disabled = false;
        return;
    }

    if (controlStatus.controlled){
        status.textContent = `${selectedAirport} is controlled by another session`;
        status.classList.add("busy");
        detail.textContent = "Viewing only. You can see the shared configuration and Dynamic ATIS, but editing is locked.";
        button.textContent = "In use";
        button.disabled = true;
        return;
    }

    status.textContent = `${selectedAirport} is available`;
    status.classList.add("available");

    if (idleReleaseNoticeAirport === selectedAirport){
        detail.textContent =
            "Control was automatically released after 10 minutes without ATIS editing activity.";
    }
    else{
        detail.textContent = "Viewing only until you explicitly take control.";
    }

    button.textContent = "Take control";
    button.disabled = false;
}


async function takeAirportControl(airport){
    if (!airport){
        return false;
    }

    const existingToken = getStoredControlToken(airport);

    try {
        const response = await fetch(
            `/api/airports/${airport}/control/`,
            {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    controller_id: controllerSessionId,
                    lease_token: existingToken || null
                })
            }
        );
        const data = await response.json();

        if (!response.ok || data.status !== "ok"){
            controlToken = null;
            forgetControlToken(airport);
            setEditingEnabled(false);

            // Only a genuine lease conflict should be displayed as
            // "controlled by another session". Previously every failed API
            // response (404, 500, Worker routing error, etc.) was mapped to a
            // fake conflict, which caused the status to flash busy and then
            // immediately return to available after the next status refresh.
            if (response.status === 409 && data.status === "control_conflict"){
                controlStatus = data.control || {
                    controlled: true,
                    controlled_by_you: false,
                    expires_at: null,
                    seconds_remaining: 0
                };
                renderControlStatus();
                await loadAirportInformation(airport);
                return false;
            }

            console.error(
                "Could not take ATIS control:",
                data.message || `HTTP ${response.status}`
            );

            controlStatus = {
                controlled: false,
                controlled_by_you: false,
                expires_at: null,
                seconds_remaining: 0
            };
            renderControlStatus();

            const detail = document.getElementById("atis-control-detail");
            if (detail){
                if (
                    response.status === 404 &&
                    (data.message || "").toLowerCase().includes("api endpoint not found")
                ){
                    detail.textContent =
                        "Cloudflare Worker is using an older API allowlist. Deploy the control-lock Worker bundled with this project.";
                }
                else{
                    detail.textContent =
                        data.message ||
                        `Control request failed (HTTP ${response.status}).`;
                }
            }

            return false;
        }

        controlToken = data.lease_token;
        rememberControlToken(airport, controlToken);
        controlStatus = data.control;
        configurationRevision = data.configuration_revision || 0;
        sharedConfiguration = data.shared_configuration || null;
        idleReleaseNoticeAirport = null;
        startControlIdleTracking(true);
        startControlHeartbeat();
        await loadAirportInformation(airport);
        return true;
    }
    catch (error){
        console.error("Could not take ATIS control:", error);
        return false;
    }
}


async function releaseAirportControl(airport, reload=true, reason=null){
    if (!airport || !controlToken){
        return true;
    }

    try {
        const response = await fetch(
            `/api/airports/${airport}/control/`,
            {
                method: "DELETE",
                headers: controlRequestHeaders(false)
            }
        );

        if (!response.ok){
            const data = await response.json().catch(() => ({}));
            console.warn("Control release failed:", data.message || response.status);
        }
    }
    catch (error){
        console.error("Could not release ATIS control:", error);
    }

    forgetControlToken(airport);
    controlToken = null;
    controlStatus = {
        controlled: false,
        controlled_by_you: false,
        expires_at: null,
        seconds_remaining: 0
    };
    stopControlHeartbeat();
    stopControlIdleTracking();

    if (reason === "idle"){
        idleReleaseNoticeAirport = airport;
    }

    renderControlStatus();
    setEditingEnabled(false);

    if (reload && selectedAirport === airport){
        await loadAirportInformation(airport);
    }

    return true;
}


function effectiveIdleTimeoutMs(){
    const serverSeconds = Number(controlStatus.idle_timeout_seconds);

    if (Number.isFinite(serverSeconds) && serverSeconds > 0){
        return serverSeconds * 1000;
    }

    return CONTROL_IDLE_TIMEOUT_MS;
}


function initializeLastActivityFromServer(){
    const timeoutMs = effectiveIdleTimeoutMs();
    const serverRemaining = Number(controlStatus.idle_seconds_remaining);

    if (
        Number.isFinite(serverRemaining) &&
        serverRemaining >= 0 &&
        serverRemaining <= timeoutMs / 1000
    ){
        lastControlActivityAt =
            Date.now() - (timeoutMs - serverRemaining * 1000);
    }
    else{
        lastControlActivityAt = Date.now();
    }
}


function startControlIdleTracking(resetFromNow=false){
    if (!selectedAirport || !controlStatus.controlled_by_you || !controlToken){
        return;
    }

    if (resetFromNow){
        lastControlActivityAt = Date.now();
    }
    else if (lastControlActivityAt === null){
        initializeLastActivityFromServer();
    }

    if (controlIdleTimer === null){
        controlIdleTimer = setInterval(
            checkControlIdleState,
            CONTROL_IDLE_CHECK_MS
        );
    }

    checkControlIdleState();
}


function stopControlIdleTracking(){
    if (controlIdleTimer !== null){
        clearInterval(controlIdleTimer);
        controlIdleTimer = null;
    }

    lastControlActivityAt = null;
    controlIdleWarningActive = false;
    controlIdleReleaseInProgress = false;

    const keepButton = document.getElementById("atis-keep-control-button");
    if (keepButton){
        keepButton.hidden = true;
    }
}


function registerControlActivity(){
    if (!controlStatus.controlled_by_you || !controlToken){
        return;
    }

    lastControlActivityAt = Date.now();
    controlIdleWarningActive = false;
    idleReleaseNoticeAirport = null;
    renderControlStatus();
}


function isControlIdleExpiredLocally(){
    if (lastControlActivityAt === null){
        return false;
    }

    return (
        Date.now() - lastControlActivityAt
        >= effectiveIdleTimeoutMs()
    );
}


function checkControlIdleState(){
    if (!controlStatus.controlled_by_you || !controlToken){
        return;
    }

    if (lastControlActivityAt === null){
        initializeLastActivityFromServer();
    }

    const elapsed = Date.now() - lastControlActivityAt;
    const timeoutMs = effectiveIdleTimeoutMs();
    const warningAtMs = Math.min(
        CONTROL_IDLE_WARNING_MS,
        Math.max(0, timeoutMs - 60 * 1000)
    );

    if (elapsed >= timeoutMs){
        expireControlDueToIdle();
        return;
    }

    const warningNow = elapsed >= warningAtMs;

    if (warningNow !== controlIdleWarningActive || warningNow){
        controlIdleWarningActive = warningNow;
        renderControlStatus();
    }
}


async function keepAirportControlActive(){
    if (
        !selectedAirport ||
        !controlStatus.controlled_by_you ||
        !controlToken
    ){
        return;
    }

    const airport = selectedAirport;
    const tokenAtStart = controlToken;

    try {
        const response = await fetch(
            `/api/airports/${airport}/control/heartbeat/`,
            {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    controller_id: controllerSessionId,
                    lease_token: tokenAtStart,
                    user_activity: true
                })
            }
        );
        const data = await response.json();

        if (!response.ok || data.status !== "ok"){
            if (response.status === 409){
                handleLostControl(airport);
            }
            else{
                console.warn(
                    "Could not keep ATIS control active:",
                    data.message || `HTTP ${response.status}`
                );
            }
            return;
        }

        if (selectedAirport === airport && controlToken === tokenAtStart){
            controlStatus = data.control;
            lastControlActivityAt = Date.now();
            controlIdleWarningActive = false;
            renderControlStatus();
        }
    }
    catch (error){
        console.warn("Could not keep ATIS control active:", error);
    }
}


async function expireControlDueToIdle(){
    if (
        controlIdleReleaseInProgress ||
        !selectedAirport ||
        !controlStatus.controlled_by_you ||
        !controlToken
    ){
        return;
    }

    controlIdleReleaseInProgress = true;
    const airport = selectedAirport;

    // Stop heartbeats immediately so an abandoned page cannot renew the
    // technical 90-second lease while the idle release is being processed.
    stopControlHeartbeat();

    await releaseAirportControl(
        airport,
        true,
        "idle"
    );
}


function startControlHeartbeat(){
    // Airport information is refreshed every 15 seconds. Do not recreate the
    // 25-second heartbeat timer on every refresh, otherwise the interval would
    // keep getting reset before it ever has a chance to fire.
    if (controlHeartbeatTimer !== null){
        return;
    }

    if (!selectedAirport || !controlStatus.controlled_by_you || !controlToken){
        return;
    }

    controlHeartbeatTimer = setInterval(async () => {
        const airport = selectedAirport;
        const tokenAtStart = controlToken;

        // Idle expiry takes priority over the 90-second technical lease.
        if (isControlIdleExpiredLocally()){
            await expireControlDueToIdle();
            return;
        }

        try {
            const response = await fetch(
                `/api/airports/${airport}/control/heartbeat/`,
                {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({
                        controller_id: controllerSessionId,
                        lease_token: tokenAtStart,
                        user_activity: false
                    })
                }
            );
            const data = await response.json();

            if (!response.ok || data.status !== "ok"){
                if (response.status === 409){
                    handleLostControl(airport);
                }
                else{
                    console.warn(
                        "ATIS control heartbeat returned an error:",
                        data.message || `HTTP ${response.status}`
                    );
                }
                return;
            }

            if (selectedAirport === airport && controlToken === tokenAtStart){
                controlStatus = data.control;
                renderControlStatus();
            }
        }
        catch (error){
            console.warn("ATIS control heartbeat failed:", error);
        }
    }, CONTROL_HEARTBEAT_MS);
}


function stopControlHeartbeat(){
    if (controlHeartbeatTimer !== null){
        clearInterval(controlHeartbeatTimer);
        controlHeartbeatTimer = null;
    }
}


function handleLostControl(airport){
    forgetControlToken(airport);
    controlToken = null;
    controlStatus = {
        controlled: true,
        controlled_by_you: false,
        expires_at: null,
        seconds_remaining: 0
    };
    stopControlHeartbeat();
    stopControlIdleTracking();
    renderControlStatus();
    setEditingEnabled(false);

    if (selectedAirport === airport){
        loadAirportInformation(airport);
    }
}


async function syncActiveAtisConfiguration(){
    if (!selectedAirport){
        return true;
    }

    if (!controlStatus.controlled_by_you || !controlToken){
        return false;
    }

    const payload = {
        code: selectedAtisLetter || null,
        runway: selectedRunwayIdent || null,
        approach: selectedApproach || null,
        runway_condition: selectedRunwayCondition,
        info: selectedInfoLine.trim(),
        expected_revision: configurationRevision
    };

    try {
        const response = await fetch(
            `/api/airports/${selectedAirport}/active-atis/`,
            {
                method: "POST",
                headers: controlRequestHeaders(true),
                body: JSON.stringify(payload)
            }
        );

        const data = await response.json();

        if (!response.ok || data.status !== "ok"){
            if (response.status === 409){
                if (data.status === "revision_conflict"){
                    configurationRevision = data.current_revision || 0;
                    sharedConfiguration = data.configuration || null;
                    applySharedConfiguration(sharedConfiguration);
                    await loadAirportInformation(selectedAirport);
                }
                else{
                    handleLostControl(selectedAirport);
                }
            }
            throw new Error(data.message || "Active ATIS configuration could not be saved");
        }

        sharedConfiguration = data.configuration || null;
        configurationRevision = data.configuration_revision || data.configuration?.revision || 0;
        return true;
    }
    catch (error){
        console.error("Could not synchronize active ATIS:", error);
        return false;
    }
}


function queueConfigurationCommit(){
    if (!selectedAirport || !controlStatus.controlled_by_you){
        return;
    }

    configurationWriteChain = configurationWriteChain
        .then(async () => {
            const airport = selectedAirport;
            const synchronized = await syncActiveAtisConfiguration();

            if (synchronized && selectedAirport === airport){
                await loadAirportInformation(airport);
            }
        })
        .catch(error => {
            console.error("ATIS configuration write queue failed:", error);
        });
}


async function clearActiveAtisConfiguration(airport){
    if (!airport || !controlStatus.controlled_by_you || !controlToken){
        return false;
    }

    try {
        const response = await fetch(
            `/api/airports/${airport}/active-atis/`,
            {
                method: "DELETE",
                headers: controlRequestHeaders(true),
                body: JSON.stringify({
                    expected_revision: configurationRevision
                })
            }
        );
        const data = await response.json();

        if (!response.ok || data.status !== "ok"){
            if (response.status === 409 && data.status === "revision_conflict"){
                configurationRevision = data.current_revision || 0;
            }
            return false;
        }

        sharedConfiguration = null;
        configurationRevision = 0;
        applySharedConfiguration(null);
        return true;
    }
    catch (error){
        console.error("Could not clear active ATIS configuration:", error);
        return false;
    }
}


function updateRevertButtonState(){
    const button = document.getElementById("revert-recommended");

    if (!button){
        return;
    }

    const hasControllerOverride = Boolean(
        selectedRunwayIdent || selectedApproach
    );

    button.disabled = !controlStatus.controlled_by_you || !hasControllerOverride;
    button.textContent = hasControllerOverride
        ? "↩ Use recommended"
        : "✓ Following recommendation";
}


function revertToRecommendedConfiguration(){
    if (!controlStatus.controlled_by_you){
        return;
    }

    registerControlActivity();

    selectedRunwayIdent = null;
    selectedApproach = null;

    if (activeRunway){
        activeRunway.classList.remove("active");
        activeRunway = null;
    }

    removeActiveButton("approach");
    updateRevertButtonState();
    queueConfigurationCommit();
}


// Dynamic ATIS preview
async function updateDynamicAtis(){
    const output = document.getElementById("dynamic-atis-output");
    const meta = document.getElementById("dynamic-atis-meta");
    const copyButton = document.getElementById("copy-atis");

    if (!output){
        return;
    }

    const requestId = ++previewRequestId;

    if (!selectedAirport){
        output.textContent = "Select an airport to generate ATIS.";
        if (meta) meta.textContent = "Uses the server-side METAR cache.";
        if (copyButton) copyButton.disabled = true;
        return;
    }

    const query = new URLSearchParams({
        icao: selectedAirport,
        rwycond: selectedRunwayCondition,
    });

    if (selectedAtisLetter){
        query.set("code", selectedAtisLetter);
    }
    if (selectedApproach){
        query.set("appr", selectedApproach);
    }
    if (selectedRunwayIdent){
        query.set("rwy", selectedRunwayIdent);
    }
    const normalizedInfoLine = selectedInfoLine.trim();

    if (normalizedInfoLine){
        query.set("info", normalizedInfoLine);
    }

    output.textContent = "Generating ATIS from cached weather...";
    if (meta){
        meta.textContent = controlStatus.controlled_by_you
            ? "You control this airport. Preview and EuroScope use the same shared configuration."
            : "Viewing the shared server-side ATIS configuration.";
    }
    if (copyButton) copyButton.disabled = true;

    try {
        const response = await fetch(
            `/api/atis-preview/?${query.toString()}`,
            { headers: controlRequestHeaders(false) }
        );
        const data = await response.json();

        if (requestId !== previewRequestId){
            return;
        }

        if (!response.ok || data.status !== "ok"){
            output.textContent = data.message || "ATIS preview could not be generated.";
            if (meta) meta.textContent = "Preview unavailable.";
            return;
        }

        output.textContent = data.atis;
        if (meta){
            const controlText = controlStatus.controlled_by_you
                ? " · you have control"
                : (controlStatus.controlled ? " · view only" : " · no active editor");
            meta.textContent = `${selectedAirport} · Information ${data.code}${controlText}`;
        }
        if (copyButton) copyButton.disabled = false;
    }
    catch (error){
        if (requestId !== previewRequestId){
            return;
        }

        console.error("ATIS preview request failed:", error);
        output.textContent = "ATIS preview could not be loaded.";
        if (meta) meta.textContent = "Preview request failed.";
    }
}


// Copy buttons
function copyUrlToClipboard(){
    navigator.clipboard
        .writeText(getEuroscopeLink().value)
        .then(() => {
            alert("EuroScope link copied to clipboard!");
        });
}


function copyAtisToClipboard(){
    const output = document.getElementById("dynamic-atis-output");

    if (!output || !output.textContent){
        return;
    }

    navigator.clipboard
        .writeText(output.textContent)
        .then(() => {
            alert("ATIS copied to clipboard!");
        });
}


function getEuroscopeLink(){
    return document.getElementById("euroscope-link");
}

