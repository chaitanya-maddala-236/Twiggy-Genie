const state = {
  token: sessionStorage.getItem("tg_token"),
  sessionId: sessionStorage.getItem("tg_session_id"),
  profile: null,
  authMode: "login",
  language: localStorage.getItem("tg_language") || "en",
  voiceOutput: localStorage.getItem("tg_voice_output") !== "false",
  voiceName: localStorage.getItem("tg_voice_name") && localStorage.getItem("tg_voice_name") !== "auto"
    ? localStorage.getItem("tg_voice_name") : "elevenlabs",
  currentGroup: null,
  lastOrderStatuses: new Map(),
  eventController: null,
  modalReturnFocus: null,
  signupCoordinates: null,
  pendingProfileCoordinates: null,
  swiggyAddressPage: 1,
};

const $ = (id) => document.getElementById(id);
const money = (value) => `₹${Number(value || 0).toLocaleString("en-IN")}`;
const ORDER_STEPS = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"];

function setJourneyStage(stage) {
  const stages = ["craving", "discovery", "choice", "checkout", "delivery"];
  const active = stages.indexOf(stage);
  document.body.dataset.journeyStage = stages[Math.max(0, active)];
  document.querySelectorAll("[data-journey-step]").forEach((step, index) => {
    step.classList.toggle("active", index === active);
    step.classList.toggle("complete", active >= 0 && index < active);
  });
}

async function api(path, options = {}) {
  const headers = new Headers(options.headers || {});
  if (state.token) headers.set("Authorization", `Bearer ${state.token}`);
  if (options.body && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  const response = await fetch(path, { ...options, headers, credentials: "same-origin" });
  const type = response.headers.get("content-type") || "";
  const body = type.includes("application/json") ? await response.json() : await response.text();
  if (!response.ok) {
    const detail = body?.error?.message || body?.detail || `Request failed (${response.status})`;
    const error = new Error(detail);
    error.code = body?.error?.code;
    error.status = response.status;
    throw error;
  }
  return body;
}

function toast(message) {
  const element = $("toast");
  element.textContent = message;
  element.classList.add("show");
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => element.classList.remove("show"), 2600);
}

if (window.TwiggySpeech) {
  window.TwiggySpeech.getAuthToken = () => state.token;
  window.TwiggySpeech.onFallback = () => toast("ElevenLabs voice is unavailable right now. Using your device voice instead.");
}

function createMessage(role, text = "") {
  const list = $("message-list");
  $("welcome-block").hidden = true;
  const wrapper = document.createElement("article");
  wrapper.className = `message ${role}`;
  const meta = document.createElement("div");
  meta.className = "message-meta";
  meta.textContent = role === "user" ? "YOU / NOW" : "GENIE / RESPONSE";
  const bubble = document.createElement("div");
  bubble.className = "bubble";
  bubble.textContent = text;
  wrapper.append(meta, bubble);
  if (role === "assistant") {
    const controls = document.createElement("div");
    controls.className = "message-actions";
    controls.hidden = !String(text || "").trim() || !window.TwiggySpeech;
    const listen = document.createElement("button");
    listen.type = "button";
    listen.textContent = "Listen";
    listen.setAttribute("aria-label", "Listen to this Genie message");
    listen.addEventListener("click", () => {
      if (!bubble.textContent.trim()) return;
      window.TwiggySpeech?.playNow(bubble.textContent, { language: state.language, voiceName: state.voiceName });
      $("speech-pause").textContent = "Pause";
    });
    controls.append(listen);
    wrapper.append(controls);
  }
  list.append(wrapper);
  list.scrollTop = list.scrollHeight;
  return { wrapper, bubble };
}

function appendToolTrace(wrapper, calls) {
  if (!calls?.length) return;
  let trace = wrapper.querySelector(".tool-trace");
  if (!trace) {
    trace = document.createElement("div");
    trace.className = "tool-trace";
    trace.setAttribute("role", "status");
    trace.setAttribute("aria-live", "polite");
    const mark = document.createElement("span");
    mark.className = "tool-summary-mark";
    mark.setAttribute("aria-hidden", "true");
    mark.textContent = "✦";
    const copy = document.createElement("span");
    copy.className = "tool-summary-copy";
    trace.append(mark, copy);
    wrapper.append(trace);
  }
  const completed = calls.filter((call) => call.status === "complete");
  const menusChecked = completed.filter((call) => call.tool === "get_menu").length;
  const copy = trace.querySelector(".tool-summary-copy");
  if (menusChecked) {
    copy.textContent = state.language === "hinglish"
      ? `Genie ne ${menusChecked} restaurant menus check karke aapke liye match dhoonda.`
      : `Genie checked ${menusChecked} restaurant menus for your match.`;
  } else if (completed.some((call) => call.tool === "search_restaurants")) {
    copy.textContent = state.language === "hinglish" ? "Aas-paas ke restaurant check complete." : "Nearby restaurant search complete.";
  } else if (completed.some((call) => call.tool === "preview_order")) {
    copy.textContent = state.language === "hinglish" ? "Aapka order preview taiyaar hai." : "Your order preview is ready.";
  } else if (completed.some((call) => call.tool === "track_order")) {
    copy.textContent = state.language === "hinglish" ? "Genie ne order status check kiya." : "Genie checked your order status.";
  }
}

function dishArtFor(dish) {
  const name = String(dish.name || "").toLowerCase();
  if (/paneer\s+(butter\s+masala|curry)/.test(name)) return { src: "/static/assets/dish-paneer.png", label: "Illustrative paneer curry" };
  if (/\bdosa\b/.test(name)) return { src: "/static/assets/dish-dosa.png", label: "Illustrative masala dosa" };
  if (/chicken\s+(dum\s+)?biryani/.test(name)) return { src: "/static/assets/dish-chicken-biryani.png", label: "Illustrative chicken biryani" };
  if (/\bbiryani\b/.test(name) && dish.veg_type === "veg") return { src: "/static/assets/dish-veg-biryani.png", label: "Illustrative vegetable biryani" };
  return { src: "/static/assets/genie-companion.png", label: "" };
}

function appendRecommendation(wrapper, recommendation) {
  if (!recommendation?.dish || !recommendation?.restaurant) return;
  const card = document.createElement("div");
  card.className = "recommendation-card";
  const top = document.createElement("div");
  top.className = "recommendation-topline";
  const cuisine = document.createElement("span");
  cuisine.textContent = recommendation.restaurant.cuisine || "RESTAURANT MATCH";
  const rating = document.createElement("span");
  rating.textContent = `${Number(recommendation.restaurant.rating || 0).toFixed(1)} ★`;
  top.append(cuisine, rating);
  const artwork = dishArtFor(recommendation.dish);
  const artFrame = document.createElement("div");
  artFrame.className = "recommendation-art";
  const mascot = document.createElement("img");
  mascot.className = "recommendation-art-image";
  mascot.src = artwork.src;
  mascot.alt = artwork.label;
  if (!artwork.label) mascot.setAttribute("aria-hidden", "true");
  const artLabel = document.createElement("span");
  artLabel.className = "recommendation-art-label";
  artLabel.textContent = artwork.label ? "CATEGORY ART" : "GENIE PICK";
  artFrame.append(mascot, artLabel);
  const dishName = document.createElement("strong");
  dishName.className = "recommendation-dish";
  dishName.textContent = recommendation.dish.name;
  const restaurantName = document.createElement("div");
  restaurantName.className = "recommendation-restaurant";
  restaurantName.textContent = recommendation.restaurant.name;
  const details = document.createElement("div");
  details.className = "recommendation-details";
  const badges = [
    money(recommendation.dish.price_rupees),
    `${recommendation.restaurant.eta_minutes} min ETA`,
    `${recommendation.dish.veg_type}${recommendation.dish.jain_friendly ? " · Jain-friendly" : ""}`,
    `Spice ${recommendation.dish.spice_level}/5`,
    (recommendation.dish.allergens || []).length ? `Allergens: ${recommendation.dish.allergens.join(", ")}` : "No listed allergens",
  ];
  for (const value of badges) {
    const badge = document.createElement("span");
    badge.textContent = value;
    details.append(badge);
  }
  card.append(artFrame, top, dishName, restaurantName, details);
  wrapper.append(card);
}

function appendAlternatives(wrapper, alternatives) {
  if (!alternatives?.length) return;
  const section = document.createElement("section");
  section.className = "alternative-picks";
  const heading = document.createElement("div");
  heading.className = "alternative-heading";
  heading.innerHTML = "<span>MORE OPTIONS</span><span>Pick what sounds good</span>";
  const list = document.createElement("div");
  list.className = "alternative-list";
  alternatives.forEach((option, index) => {
    if (!option?.dish || !option?.restaurant) return;
    const button = document.createElement("button");
    button.className = "alternative-pick";
    button.type = "button";
    const copy = document.createElement("span");
    copy.className = "alternative-copy";
    const name = document.createElement("strong");
    name.textContent = option.dish.name;
    const details = document.createElement("span");
    details.textContent = `${option.restaurant.name} · ${money(option.dish.price_rupees)} · ${option.restaurant.eta_minutes} min`;
    copy.append(name, details);
    const action = document.createElement("span");
    action.className = "alternative-action";
    action.textContent = "Choose instead ↗";
    button.append(copy, action);
    button.addEventListener("click", () => {
      section.querySelectorAll(".alternative-pick").forEach((choice) => { choice.disabled = true; });
      action.textContent = "Switching…";
      sendChat(`choose option ${index + 1} instead`);
    });
    list.append(button);
  });
  if (!list.childElementCount) return;
  section.append(heading, list);
  wrapper.append(section);
}

function appendClosedCatalogOptions(wrapper, options) {
  if (!options?.length) return;
  const section = document.createElement("section");
  section.className = "closed-catalog-options";
  section.setAttribute("aria-label", "Matching menu items from restaurants that are closed");
  const heading = document.createElement("div");
  heading.className = "closed-catalog-heading";
  const title = document.createElement("strong");
  title.textContent = "MATCHING MENU ITEMS";
  const status = document.createElement("span");
  status.textContent = "CLOSED NOW";
  heading.append(title, status);
  const list = document.createElement("div");
  list.className = "closed-catalog-list";
  list.setAttribute("role", "list");
  options.forEach((option) => {
    if (!option?.dish || !option?.restaurant) return;
    const item = document.createElement("article");
    item.className = "closed-catalog-item";
    item.setAttribute("role", "listitem");
    const name = document.createElement("strong");
    name.textContent = option.dish.name;
    const details = document.createElement("span");
    details.textContent = `${option.restaurant.name} · ${money(option.dish.price_rupees)}`;
    const hours = document.createElement("small");
    hours.textContent = option.restaurant.availability_label || "Closed now";
    item.append(name, details, hours);
    list.append(item);
  });
  if (!list.childElementCount) return;
  section.append(heading, list);
  wrapper.append(section);
}

function appendPreview(wrapper, preview, source = "chat") {
  if (!preview) return;
  setJourneyStage("checkout");
  const card = document.createElement("div");
  card.className = "preview-card";
  const mascot = document.createElement("img");
  mascot.className = "preview-mascot";
  mascot.src = "/static/assets/genie-companion.png";
  mascot.alt = "Twiggy Genie beside your order preview";
  card.append(mascot);
  const title = document.createElement("div");
  title.className = "preview-card-title";
  title.innerHTML = "<span>ORDER PREVIEW</span><span>AWAITING APPROVAL</span>";
  card.append(title);
  const restaurant = document.createElement("div");
  restaurant.className = "preview-line preview-restaurant";
  restaurant.textContent = `${preview.restaurant?.name || "Restaurant"} · ${preview.eta_minutes || 0} min ETA`;
  card.append(restaurant);
  if (state.profile?.allergens?.length) {
    const allergyContext = document.createElement("div");
    allergyContext.className = "preview-safety-note";
    allergyContext.textContent = `Avoiding listed allergens: ${state.profile.allergens.join(", ")}. Menu data does not confirm cross-contact safety.`;
    card.append(allergyContext);
  }
  for (const item of preview.items || []) {
    const line = document.createElement("div");
    line.className = "preview-line";
    const label = document.createElement("span");
    label.textContent = `${item.quantity} × ${item.name}`;
    const price = document.createElement("span");
    price.textContent = money(item.line_total_rupees);
    line.append(label, price);
    card.append(line);
    const safety = document.createElement("div");
    safety.className = "preview-safety-note";
    const dietLabel = item.veg_type === "veg" ? "Vegetarian" : item.veg_type === "egg" ? "Contains egg" : "Non-vegetarian";
    const jainLabel = item.jain_friendly ? " · marked Jain-friendly" : "";
    if (!Array.isArray(item.allergens)) {
      safety.textContent = `${dietLabel}${jainLabel} · Allergen information unavailable. Verify with the restaurant.`;
    } else if (item.allergens.length) {
      safety.textContent = `${dietLabel}${jainLabel} · Listed allergens: ${item.allergens.join(", ")}.`;
    } else {
      safety.textContent = `${dietLabel}${jainLabel} · No allergens listed. Cross-contact is not verified.`;
    }
    card.append(safety);
  }
  const subtotal = document.createElement("div");
  subtotal.className = "preview-line";
  subtotal.innerHTML = `<span>Subtotal</span><span>${money(preview.subtotal_rupees)}</span>`;
  card.append(subtotal);
  const charges = document.createElement("div");
  charges.className = "preview-line";
  charges.innerHTML = `<span>Additional charges</span><span>${money(preview.fees_rupees)}</span>`;
  card.append(charges);
  const address = document.createElement("div");
  address.className = "preview-address";
  address.textContent = `DELIVER TO · ${preview.delivery_address || "Address not set"}`;
  card.append(address);
  const total = document.createElement("div");
  total.className = "preview-line preview-total";
  total.innerHTML = `<span>Final total</span><strong>${money(preview.total_rupees)}</strong>`;
  card.append(total);
  const button = document.createElement("button");
  button.className = "preview-button";
  button.type = "button";
  button.innerHTML = "<span>Confirm and place order</span><span>↗</span>";
  let highValueApproved = false;
  if (preview.total_rupees > 2000 && source === "cart") {
    button.querySelector("span").textContent = "Approve high-value total";
  }
  button.addEventListener("click", async () => {
    if (preview.total_rupees > 2000 && source === "cart" && !highValueApproved) {
      highValueApproved = true;
      button.querySelector("span").textContent = "Confirm and place order";
      const note = document.createElement("div");
      note.className = "group-note";
      note.textContent = "High-value total approved. Review once more, then confirm placement.";
      card.insertBefore(note, button);
      return;
    }
    button.disabled = true;
    try {
      if (source === "chat") {
        await sendChat("yes", { hideUserMessage: false });
      } else {
        const order = await api("/api/orders", { method: "POST", body: JSON.stringify({ confirmation_id: preview.confirmation_id }) });
        appendOrderCard(wrapper, order);
        await refreshCart();
        toast(`Order ${order.order_id} placed`);
      }
    } catch (error) {
      toast(error.message);
      button.disabled = false;
    }
  });
  card.append(button);
  wrapper.append(card);
  $("message-list").scrollTop = $("message-list").scrollHeight;
}

function appendOrderCard(wrapper, order) {
  if (!order) return;
  setJourneyStage("delivery");
  const card = document.createElement("div");
  card.className = "preview-card order-result-card";
  card.dataset.orderId = order.order_id;
  const title = document.createElement("div");
  title.className = "preview-card-title";
  const titleLabel = document.createElement("span");
  titleLabel.textContent = "ORDER TRACKING";
  const sourceLabel = document.createElement("span");
  sourceLabel.className = "order-source-tag";
  sourceLabel.textContent = order.fulfillment_mode === "SIMULATED" ? "LOCAL SIMULATOR" : "PARTNER FULFILLMENT";
  title.append(titleLabel, sourceLabel);
  const line = document.createElement("div");
  line.className = "preview-line order-summary-line";
  line.textContent = `${order.order_id} · ${money(order.total_rupees)}`;
  const eta = document.createElement("div");
  eta.className = "preview-line";
  eta.textContent = `${order.restaurant?.name || "Restaurant"} · ETA ${order.eta_minutes} min`;
  const itemSummary = document.createElement("div");
  itemSummary.className = "preview-line order-items-line";
  itemSummary.textContent = (order.items || []).map((item) => `${item.quantity} × ${item.name}`).join(" · ") || "Order items unavailable";
  const address = document.createElement("div");
  address.className = "preview-line order-address-line";
  address.textContent = `Delivery address · ${order.delivery_address || "Not set"}`;
  const journey = document.createElement("div");
  journey.className = "order-journey";
  journey.setAttribute("aria-label", `Order ${order.order_id} delivery progress`);
  const art = document.createElement("div");
  art.className = "order-journey-art";
  const image = document.createElement("img");
  image.alt = "";
  image.setAttribute("aria-hidden", "true");
  art.append(image);
  const status = document.createElement("div");
  status.className = "order-status-label";
  const route = document.createElement("div");
  route.className = "order-route";
  route.setAttribute("role", "progressbar");
  route.setAttribute("aria-label", "Order lifecycle progress");
  route.setAttribute("aria-valuemin", "0");
  route.setAttribute("aria-valuemax", "4");
  const fill = document.createElement("div");
  fill.className = "order-route-fill";
  route.append(fill);
  const steps = document.createElement("ol");
  steps.className = "order-steps";
  steps.setAttribute("aria-label", "Order status history");
  for (const label of ["Placed", "Accepted", "Preparing", "On its way", "Delivered"]) {
    const step = document.createElement("li");
    step.textContent = label;
    steps.append(step);
  }
  journey.append(art, status, route, steps);
  const cancel = document.createElement("button");
  cancel.className = "order-cancel-button";
  cancel.type = "button";
  cancel.textContent = "Cancel order";
  cancel.addEventListener("click", async () => {
    if (!window.confirm(`Cancel order ${order.order_id}?`)) return;
    cancel.disabled = true;
    try {
      const result = await api(`/api/orders/${encodeURIComponent(order.order_id)}/cancel`, { method: "POST" });
      updateOrderCardStatus(order.order_id, result.status);
      state.lastOrderStatuses.set(order.order_id, result.status);
      toast("Order cancelled");
    } catch (error) {
      toast(error.message);
      cancel.disabled = false;
    }
  });
  const fulfillmentNote = document.createElement("div");
  fulfillmentNote.className = "order-fulfillment-note";
  fulfillmentNote.textContent = order.fulfillment_mode === "SIMULATED"
    ? "Order status and delivery progress are simulated by Twiggy's local commerce backend."
    : "Order status is supplied by the connected delivery provider.";
  card.append(title, line, eta, itemSummary, address, fulfillmentNote, journey, cancel);
  wrapper.append(card);
  updateOrderCardStatus(order.order_id, order.status);
  state.lastOrderStatuses.set(order.order_id, order.status);
}

function updateOrderCardStatus(orderId, nextStatus) {
  document.querySelectorAll(".order-result-card").forEach((card) => {
    if (card.dataset.orderId !== orderId) return;
    const journey = card.querySelector(".order-journey");
    const image = card.querySelector(".order-journey-art img");
    const status = card.querySelector(".order-status-label");
    const steps = [...card.querySelectorAll(".order-steps li")];
    const current = ORDER_STEPS.indexOf(nextStatus);
    const active = nextStatus === "OUT_FOR_DELIVERY" || nextStatus === "DELIVERED";
    journey.dataset.status = nextStatus;
    journey.style.setProperty("--route-progress", `${Math.max(0, current) / 4 * 100}%`);
    journey.querySelector(".order-route").setAttribute("aria-valuenow", String(Math.max(0, current)));
    image.src = active ? "/static/assets/delivery-route.png" : "/static/assets/genie-companion.png";
    image.alt = "";
    status.textContent = nextStatus === "DELIVERED" ? "DELIVERED · YOUR MEAL HAS ARRIVED" : nextStatus === "CANCELLED" ? "ORDER CANCELLED" : String(nextStatus).replaceAll("_", " ");
    steps.forEach((step, index) => {
      step.classList.toggle("done", current >= index && current >= 0);
      step.classList.toggle("current", current === index);
      if (current === index) step.setAttribute("aria-current", "step");
      else step.removeAttribute("aria-current");
    });
    if (nextStatus === "CANCELLED") steps.forEach((step) => step.classList.remove("current"));
    const live = card.querySelector(".order-live-tag");
    live.textContent = nextStatus === "DELIVERED" ? "ARRIVED" : nextStatus === "CANCELLED" ? "CANCELLED" : "LIVE";
    const cancel = card.querySelector(".order-cancel-button");
    cancel.hidden = !["PLACED", "ACCEPTED"].includes(nextStatus);
  });
}

function renderCart(cart) {
  if (!cart) return;
  if (cart.items?.length && document.body.dataset.journeyStage !== "delivery") setJourneyStage("checkout");
  const itemsHost = $("cart-items");
  itemsHost.replaceChildren();
  const items = cart.items || [];
  const previousCount = Number($("cart-count").textContent || 0);
  $("cart-count").textContent = String(items.reduce((sum, item) => sum + Number(item.quantity || 0), 0));
  $("mobile-cart-count").textContent = $("cart-count").textContent;
  if (previousCount !== Number($("cart-count").textContent)) {
    $("cart-count").classList.remove("pop");
    void $("cart-count").offsetWidth;
    $("cart-count").classList.add("pop");
  }
  $("cart-restaurant").replaceChildren();
  const pip = document.createElement("span");
  pip.className = "restaurant-pip";
  const restaurantName = document.createElement("span");
  restaurantName.textContent = cart.restaurant?.name || "Waiting for a selection";
  $("cart-restaurant").append(pip, restaurantName);
  if (!items.length) {
    const empty = document.createElement("div");
    empty.className = "cart-empty";
    empty.innerHTML = '<img class="empty-genie" src="/static/assets/genie-companion.png" alt="" /><strong>Your cart is clear</strong><span>Tell Genie what sounds good and your meal will appear here.</span>';
    itemsHost.append(empty);
  } else {
    for (const item of items) {
      const card = document.createElement("div");
      card.className = "cart-item";
      const head = document.createElement("div");
      head.className = "cart-item-head";
      const name = document.createElement("span");
      name.className = "cart-item-name";
      name.textContent = item.name;
      const price = document.createElement("span");
      price.className = "cart-item-price";
      price.textContent = money(item.line_total_rupees);
      head.append(name, price);
      const meta = document.createElement("div");
      meta.className = "cart-item-meta";
      const counter = document.createElement("div");
      counter.className = "quantity-controls";
      const minus = document.createElement("button");
      minus.type = "button";
      minus.textContent = "−";
      minus.setAttribute("aria-label", `Decrease ${item.name} quantity`);
      const qty = document.createElement("span");
      qty.className = "quantity-value";
      qty.textContent = String(item.quantity);
      const plus = document.createElement("button");
      plus.type = "button";
      plus.textContent = "+";
      plus.setAttribute("aria-label", `Increase ${item.name} quantity`);
      const updateQuantity = async (next) => {
        try { renderCart(await api(`/api/cart/items/${encodeURIComponent(item.dish_id)}`, { method: "PATCH", body: JSON.stringify({ quantity: next }) })); }
        catch (error) { toast(error.message); }
      };
      minus.addEventListener("click", () => updateQuantity(Math.max(0, item.quantity - 1)));
      plus.addEventListener("click", () => updateQuantity(Math.min(20, item.quantity + 1)));
      counter.append(minus, qty, plus);
      const diet = document.createElement("span");
      diet.className = "diet-indicator";
      diet.textContent = item.eligible ? "✓ RESTRICTIONS CHECKED" : "! REVIEW";
      const remove = document.createElement("button");
      remove.className = "remove-item";
      remove.type = "button";
      remove.textContent = "×";
      remove.setAttribute("aria-label", `Remove ${item.name}`);
      remove.addEventListener("click", async () => {
        try { renderCart(await api(`/api/cart/items/${encodeURIComponent(item.dish_id)}`, { method: "DELETE" })); }
        catch (error) { toast(error.message); }
      });
      meta.append(counter, diet, remove);
      card.append(head, meta);
      const safety = document.createElement("div");
      safety.className = "cart-item-safety";
      const dietLabel = item.veg_type === "veg" ? "Vegetarian" : item.veg_type === "egg" ? "Contains egg" : "Non-vegetarian";
      if (!Array.isArray(item.allergens)) {
        safety.textContent = `${dietLabel} · Allergen information unavailable`;
      } else if (item.allergens.length) {
        safety.textContent = `${dietLabel} · Listed allergens: ${item.allergens.join(", ")}`;
      } else {
        safety.textContent = `${dietLabel} · No allergens listed, cross-contact unknown`;
      }
      card.append(safety);
      itemsHost.append(card);
    }
  }
  $("cart-eta").textContent = items.length ? `${cart.eta_minutes} MIN` : "—";
  $("cart-subtotal").textContent = money(cart.subtotal_rupees);
  $("cart-total").textContent = money(cart.total_rupees);
  $("budget-value").textContent = `${money(cart.budget_limit_rupees)} LIMIT`;
  $("preview-button").disabled = !items.length || !cart.is_valid;
  $("clear-cart").disabled = !items.length;
  const warning = $("cart-warning");
  warning.hidden = cart.is_valid || !items.length;
  warning.textContent = items.length && !cart.is_valid ? "One or more items need review against your safety or budget settings." : "";
}

async function refreshCart() {
  if (!state.profile) return false;
  try { renderCart(await api("/api/cart")); return true; } catch (error) { if (error.status !== 401) toast(error.message); return false; }
}

function showProfile(profile) {
  state.profile = profile;
  $("landing-actions").hidden = true;
  $("chat-input").placeholder = "Tell Genie what you’re craving…";
  $("profile-name").textContent = profile.display_name || "Genie user";
  $("profile-city").textContent = `${profile.city} · ${profile.diet}`;
  $("profile-avatar").textContent = (profile.display_name || "G").trim().slice(0, 1).toUpperCase();
  $("connection-label").textContent = "PROFILE SYNCED";
  $("chat-input").disabled = false;
  $("send-button").disabled = !$("chat-input").value.trim();
  $("voice-input").disabled = !voiceRecognitionAvailable();
  $("budget-value").textContent = `${money(profile.budget)} LIMIT`;
  refreshCart();
  loadContextSuggestion();
  startOrderEvents();
}

async function loadProfile() {
  try {
    const profile = await api("/api/profile");
    showProfile(profile);
    closeModal($("auth-modal"));
    return true;
  } catch {
    $("connection-label").textContent = "AWAITING SESSION";
    $("chat-input").disabled = true;
    $("chat-input").placeholder = "Launch a demo or sign in to start ordering…";
    $("send-button").disabled = true;
    $("voice-input").disabled = true;
    $("landing-actions").hidden = false;
    return false;
  }
}

function showAuth() { showModal("auth-modal"); $("auth-error").textContent = ""; }
function showGuestLanding() {
  state.profile = null;
  $("landing-actions").hidden = false;
  $("chat-input").disabled = true;
  $("chat-input").placeholder = "Launch a demo or sign in to start ordering…";
  $("send-button").disabled = true;
  $("voice-input").disabled = true;
  $("connection-label").textContent = "AWAITING SESSION";
}
function showModal(id) {
  const modal = $(id);
  const wasHidden = modal.hidden;
  if (wasHidden) state.modalReturnFocus = document.activeElement;
  modal.hidden = false;
  if (wasHidden) {
    const firstField = [...modal.querySelectorAll("input, select, textarea")].find((field) => !field.disabled && field.getClientRects().length > 0);
    (firstField || modal.querySelector("button:not([disabled])"))?.focus();
  }
}
function closeModal(modal) {
  if (!modal) return;
  modal.hidden = true;
  const returnFocus = state.modalReturnFocus;
  state.modalReturnFocus = null;
  if (returnFocus instanceof HTMLElement && returnFocus.isConnected) returnFocus.focus();
}
document.addEventListener("keydown", (event) => {
  const modal = [...document.querySelectorAll(".modal-backdrop")].find((candidate) => !candidate.hidden);
  if (!modal) return;
  if (event.key === "Escape") {
    event.preventDefault();
    closeModal(modal);
    return;
  }
  if (event.key !== "Tab") return;
  const focusable = [...modal.querySelectorAll('button:not([disabled]):not([hidden]), input:not([disabled]):not([hidden]), select:not([disabled]):not([hidden]), textarea:not([disabled]):not([hidden]), [href], [tabindex]:not([tabindex="-1"])')]
    .filter((element) => element.getClientRects().length > 0);
  if (!focusable.length) return;
  const first = focusable[0];
  const last = focusable[focusable.length - 1];
  if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
  else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
});
function setAuthMode(mode) {
  state.authMode = mode;
  if (mode === "login") {
    state.signupCoordinates = null;
    $("signup-location-status").textContent = "Optional. Browser permission is requested only when pressed.";
  }
  $("login-tab").classList.toggle("selected", mode === "login");
  $("signup-tab").classList.toggle("selected", mode === "signup");
  $("login-tab").setAttribute("aria-selected", String(mode === "login"));
  $("signup-tab").setAttribute("aria-selected", String(mode === "signup"));
  $("login-tab").tabIndex = mode === "login" ? 0 : -1;
  $("signup-tab").tabIndex = mode === "signup" ? 0 : -1;
  $("auth-form").setAttribute("aria-labelledby", mode === "login" ? "login-tab" : "signup-tab");
  $("signup-fields").hidden = mode !== "signup";
  $("name-field").hidden = mode !== "signup";
  $("auth-submit-label").textContent = mode === "login" ? "Sign in" : "Create account";
  $("auth-title").innerHTML = mode === "login" ? 'Welcome to<br /><span class="headline-glow">your food feed.</span>' : 'Create your<br /><span class="headline-glow">food profile.</span>';
  $("auth-form").elements.password.autocomplete = mode === "login" ? "current-password" : "new-password";
  $("auth-form").elements.password.minLength = mode === "login" ? 1 : 8;
  $("auth-error").textContent = "";
}

async function sendChat(message, { hideUserMessage = false } = {}) {
  if (!message.trim()) return;
  if (!state.profile) { showAuth(); return; }
  const requestStartedAt = performance.now();
  window.TwiggySpeech?.stop();
  const globalPause = $("speech-pause");
  if (globalPause) globalPause.textContent = "Pause";
  const speechStream = state.voiceOutput
    ? window.TwiggySpeech?.beginStream({ language: state.language, voiceName: state.voiceName, id: `chat:${Date.now()}` })
    : null;
  setJourneyStage("discovery");
  if (!hideUserMessage) createMessage("user", message);
  $("chat-input").value = "";
  $("send-button").disabled = true;
  const { wrapper, bubble } = createMessage("assistant", "");
  const thinking = document.createElement("span");
  thinking.className = "thinking-indicator searching";
  const thinkingArt = document.createElement("img");
  thinkingArt.className = "thinking-avatar";
  thinkingArt.src = "/static/assets/genie-companion.png";
  thinkingArt.alt = "";
  thinkingArt.setAttribute("aria-hidden", "true");
  const thinkingCopy = document.createElement("span");
  thinkingCopy.className = "thinking-copy";
  const thinkingLabel = document.createElement("strong");
  thinkingLabel.textContent = state.language === "hinglish" ? "Genie aapke liye sahi meal dhoondh raha hai" : "Genie is searching for a good meal match";
  const dots = document.createElement("span");
  dots.className = "thinking-dots";
  dots.setAttribute("aria-hidden", "true");
  dots.append(document.createElement("i"), document.createElement("i"), document.createElement("i"));
  thinkingCopy.append(thinkingLabel, dots);
  thinking.append(thinkingArt, thinkingCopy);
  bubble.append(thinking);
  $("connection-label").textContent = state.language === "hinglish" ? "GENIE SOCH RAHA HAI" : "GENIE THINKING";
  const toolCalls = [];
  let searchStarted = false;
  let bufferedSearchText = "";
  try {
    const headers = { "Content-Type": "application/json" };
    if (state.token) headers.Authorization = `Bearer ${state.token}`;
    const response = await fetch("/api/chat", { method: "POST", headers, credentials: "same-origin", body: JSON.stringify({ message, session_id: state.sessionId, language: state.language }) });
    if (!response.ok) {
      const body = await response.json().catch(() => ({}));
      const requestError = new Error(body.error?.message || body.detail || `Request failed (${response.status})`);
      requestError.status = response.status;
      throw requestError;
    }
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    let finalResult = null;
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const frames = buffer.split("\n\n");
      buffer = frames.pop() || "";
      for (const frame of frames) {
        const eventLine = frame.split("\n").find((line) => line.startsWith("event: "));
        const dataLine = frame.split("\n").find((line) => line.startsWith("data: "));
        if (!eventLine || !dataLine) continue;
        const eventName = eventLine.slice(7);
        const data = JSON.parse(dataLine.slice(6));
        if (eventName === "trace") {
          toolCalls.push(data);
          if (data.tool === "search_restaurants") {
            searchStarted = true;
            thinkingLabel.textContent = state.language === "hinglish" ? "Genie nearby restaurants dekh raha hai" : "Genie is searching nearby restaurants";
          } else if (data.tool === "get_menu" && searchStarted) {
            const menuCount = toolCalls.filter((call) => call.tool === "get_menu" && call.status === "complete").length;
            thinkingLabel.textContent = state.language === "hinglish" ? `Genie menus compare kar raha hai · ${menuCount} check kiye` : `Genie is comparing restaurant menus · ${menuCount} checked`;
          } else if (data.tool === "preview_order") {
            thinkingLabel.textContent = state.language === "hinglish" ? "Genie aapka cart preview taiyaar kar raha hai" : "Genie is preparing your cart preview";
          }
          appendToolTrace(wrapper, toolCalls);
        }
        if (eventName === "token") {
          speechStream?.append(data.text);
          if (searchStarted) {
            bufferedSearchText += data.text;
          } else {
            thinking.remove();
            bubble.textContent += data.text;
            $("message-list").scrollTop = $("message-list").scrollHeight;
          }
        }
        if (eventName === "done") finalResult = data;
      }
    }
    if (!finalResult) throw new Error("The response ended before Genie could confirm the result.");
    speechStream?.finish();
    if (finalResult) {
      const hasSearchTrace = toolCalls.some((call) => call.tool === "search_restaurants");
      if (hasSearchTrace) {
        const remaining = Math.max(0, 3000 - (performance.now() - requestStartedAt));
        if (remaining > 0) {
          thinkingLabel.textContent = state.language === "hinglish" ? "Genie aapke liye best match chun raha hai" : "Genie is choosing the best verified match";
          await new Promise((resolve) => setTimeout(resolve, remaining));
        }
        bubble.textContent = finalResult.text || bufferedSearchText;
      }
      wrapper.querySelector(".message-actions")?.removeAttribute("hidden");
      thinking.remove();
      state.sessionId = finalResult.session_id || state.sessionId;
      if (state.sessionId) sessionStorage.setItem("tg_session_id", state.sessionId);
      appendRecommendation(wrapper, finalResult.recommendation);
      appendToolTrace(wrapper, finalResult.tool_calls || toolCalls);
      appendAlternatives(wrapper, finalResult.alternatives);
      appendClosedCatalogOptions(wrapper, finalResult.catalog_options);
      if (finalResult.preview) appendPreview(wrapper, finalResult.preview, "chat");
      if (finalResult.order) appendOrderCard(wrapper, finalResult.order);
      else if (finalResult.recommendation) setJourneyStage("choice");
      if (finalResult.cart) renderCart(finalResult.cart);
    }
  } catch (error) {
    speechStream?.cancel();
    thinking.remove();
    bubble.textContent = error.status === 401
      ? "Your session needs a fresh sign-in. I've kept your message below so you can continue after signing in."
      : `I couldn't confirm the result. ${error.message} I've kept your message. Refresh the cart before trying again so we don't repeat an item.`;
    wrapper.querySelector(".message-actions")?.removeAttribute("hidden");
    const input = $("chat-input");
    if (!input.value.trim()) input.value = message;
    input.style.height = "auto";
    input.style.height = `${Math.min(input.scrollHeight, 120)}px`;
    $("send-button").disabled = !input.value.trim() || !state.profile;
    if (error.status === 401) showAuth();
    if (state.profile && error.status !== 401) {
      const refresh = document.createElement("button");
      refresh.type = "button";
      refresh.className = "recovery-button";
      refresh.textContent = "Refresh cart before retrying";
      refresh.addEventListener("click", async () => {
        refresh.disabled = true;
        const refreshed = await refreshCart();
        if (refreshed) toast("Cart checked. Review it before retrying your message.");
        refresh.disabled = false;
      });
      wrapper.append(refresh);
    }
  } finally {
    $("connection-label").textContent = "PROFILE SYNCED";
    $("send-button").disabled = !state.profile || !$("chat-input").value.trim();
    $("chat-input").focus();
  }
}

function appendPreviewMessage(preview) {
  const { wrapper, bubble } = createMessage("assistant", `Cart preview is ready. ${preview.requires_high_value_confirmation ? "This is above ₹2,000, so review the amount carefully." : "Review the items and total before placing the order."}`);
  appendPreview(wrapper, preview, "cart");
  renderCart({ ...preview, items: preview.items, restaurant: preview.restaurant, total_rupees: preview.total_rupees, subtotal_rupees: preview.subtotal_rupees, budget_limit_rupees: state.profile?.budget, is_valid: true });
}

async function reviewCart() {
  try {
    const preview = await api("/api/orders/preview", { method: "POST" });
    appendPreviewMessage(preview);
    $("cart-panel").classList.remove("open");
  } catch (error) { toast(error.message); }
}

async function startOrderEvents() {
  if (state.eventController) state.eventController.abort();
  const controller = new AbortController();
  state.eventController = controller;
  const headers = {};
  if (state.token) headers.Authorization = `Bearer ${state.token}`;
  try {
    const response = await fetch("/api/events/orders", { headers, credentials: "same-origin", signal: controller.signal });
    if (!response.ok) return;
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    while (!controller.signal.aborted) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const frames = buffer.split("\n\n");
      buffer = frames.pop() || "";
      for (const frame of frames) {
        const dataLine = frame.split("\n").find((line) => line.startsWith("data: "));
        if (!dataLine) continue;
        let orders;
        try { orders = JSON.parse(dataLine.slice(6)); } catch { continue; }
        for (const order of orders) {
          const previous = state.lastOrderStatuses.get(order.order_id);
          state.lastOrderStatuses.set(order.order_id, order.status);
          updateOrderCardStatus(order.order_id, order.status);
          if (previous && previous !== order.status) {
            const text = `Live update · order ${order.order_id} is now ${String(order.status).replaceAll("_", " ").toLowerCase()}.`;
            createMessage("assistant", text);
            if (state.voiceOutput) speak(text, `order:${order.order_id}:${order.status}`);
          }
        }
      }
    }
  } catch (error) {
    if (error.name !== "AbortError") console.debug("Order event stream paused", error);
  }
}

async function loadContextSuggestion() {
  try {
    const context = await api("/api/recommendations/context");
    const grid = document.querySelector(".suggestion-grid");
    if (!grid || grid.querySelector("[data-context-suggestion]")) return;
    const button = document.createElement("button");
    button.className = "suggestion-chip context-suggestion";
    button.dataset.contextSuggestion = "true";
    button.type = "button";
    const weather = context.weather?.available ? ` · ${context.weather.summary}` : "";
    const icon = context.weather?.raining ? "☂" : "◷";
    button.append(document.createTextNode(`${icon} `));
    const span = document.createElement("span");
    span.textContent = `${context.suggested_prompt}${weather}`;
    button.append(span);
    button.addEventListener("click", () => sendChat(context.suggested_prompt));
    grid.append(button);
  } catch (error) { console.debug("Context suggestion unavailable", error); }
}

function voiceRecognitionAvailable() { return Boolean(window.TwiggySpeech?.stt.supported()); }
function refreshSpeechVoices() {
  const select = $("speech-voice-select");
  if (!select || !window.TwiggySpeech) return [];
  const voices = window.TwiggySpeech.voices();
  const options = [new Option("Warm female · ElevenLabs", "elevenlabs"), new Option("Auto · device voice", "auto")];
  for (const voice of voices) options.push(new Option(`${voice.name} · ${voice.lang}`, `${voice.name}::${voice.lang}`));
  select.replaceChildren(...options);
  select.value = options.some((option) => option.value === state.voiceName) ? state.voiceName : "auto";
  state.voiceName = select.value;
  return voices;
}
function updateVoiceCapabilityNotice() {
  const unavailable = [];
  if (!voiceRecognitionAvailable()) unavailable.push("Voice input is unavailable in this browser.");
  const note = $("voice-capability-note");
  $("speech-preview").disabled = !window.TwiggySpeech;
  $("speech-pause").disabled = !window.TwiggySpeech;
  $("speech-stop").disabled = !window.TwiggySpeech;
  note.textContent = unavailable.length ? `${unavailable.join(" ")} You can still type. Spoken replies use ElevenLabs when available, with a device voice as fallback.` : "Spoken replies use ElevenLabs when available, with a device voice as fallback.";
  note.hidden = unavailable.length === 0;
}
function speak(text, id = "") {
  if (!state.voiceOutput || !text) return;
  window.TwiggySpeech?.enqueue(text, { language: state.language, voiceName: state.voiceName, id });
}

function toggleVoiceInput() {
  if (!voiceRecognitionAvailable()) { toast("Voice input is not supported in this browser."); return; }
  if (window.TwiggySpeech.listening()) { window.TwiggySpeech.stopListening(); return; }
  window.TwiggySpeech.startListening(state.language, {
    onState: (active) => {
      state.listening = active;
      $("voice-input").classList.toggle("listening", active);
      $("voice-input").setAttribute("aria-label", active ? "Stop voice input" : "Speak your request");
    },
    onTranscript: (transcript) => {
      $("chat-input").value = transcript;
      $("chat-input").dispatchEvent(new Event("input"));
    },
    onError: (error) => toast(`Voice input ${error}`),
  });
}

async function openGroupModal() {
  if (!state.profile) { showAuth(); return; }
  showModal("group-modal");
  $("group-error").textContent = "";
  await loadRestaurantChoices();
  const code = new URLSearchParams(location.search).get("group");
  if (code) {
    $("group-code").value = code;
    try { state.currentGroup = await api(`/api/groups/${encodeURIComponent(code)}/join`, { method: "POST", body: "{}" }); renderGroup(); }
    catch (error) { $("group-error").textContent = error.message; }
  }
}

async function loadRestaurantChoices() {
  try {
    const result = await api("/api/restaurants?limit=50");
    const select = $("group-restaurant-select");
    const previous = state.currentGroup?.restaurant?.id;
    select.replaceChildren();
    for (const restaurant of result.restaurants || []) {
      const option = document.createElement("option");
      option.value = restaurant.id;
      option.textContent = `${restaurant.name} · ${restaurant.cuisine} · ${restaurant.rating.toFixed(1)}★`;
      select.append(option);
    }
    if (previous) select.value = previous;
    select.onchange = loadGroupMenu;
    if (state.currentGroup) await loadGroupMenu();
  } catch (error) { $("group-error").textContent = error.message; }
}

function renderGroup() {
  const group = state.currentGroup;
  if (!group) return;
  $("group-content").hidden = false;
  $("group-code-label").textContent = `SHARE CODE · ${group.share_code}`;
  $("group-total").textContent = money(group.total_rupees);
  $("group-members").textContent = `${group.member_count} member${group.member_count === 1 ? "" : "s"} · ${(group.members || []).map((member) => member.display_name).join(", ")}`;
  if (group.restaurant) $("group-restaurant-select").value = group.restaurant.id;
}

async function createGroup() {
  try {
    state.currentGroup = await api("/api/groups", { method: "POST", body: JSON.stringify({ title: "Group order" }) });
    renderGroup();
    await loadRestaurantChoices();
    toast("Group share link created");
  } catch (error) { $("group-error").textContent = error.message; }
}

async function joinGroup() {
  const code = $("group-code").value.trim().toUpperCase();
  if (!code) { $("group-error").textContent = "Enter a group code."; return; }
  try {
    state.currentGroup = await api(`/api/groups/${encodeURIComponent(code)}/join`, { method: "POST", body: "{}" });
    renderGroup();
    await loadRestaurantChoices();
    history.replaceState({}, "", `/?group=${encodeURIComponent(code)}`);
    toast("Joined the shared order");
  } catch (error) { $("group-error").textContent = error.message; }
}

async function loadGroupMenu() {
  if (!state.currentGroup || !$("group-restaurant-select").value) return;
  const restaurantId = state.currentGroup.restaurant?.id || $("group-restaurant-select").value;
  try {
    const result = await api(`/api/restaurants/${encodeURIComponent(restaurantId)}/menu?limit=40`);
    const host = $("group-menu");
    host.replaceChildren();
    for (const dish of result.dishes || []) {
      if (!dish.eligible_for_profile) continue;
      const row = document.createElement("div");
      row.className = "group-menu-row";
      const copy = document.createElement("div");
      copy.className = "group-menu-copy";
      const name = document.createElement("strong");
      name.textContent = dish.name;
      const meta = document.createElement("span");
      meta.textContent = `${money(dish.price_rupees)} · spice ${dish.spice_level}/5 · ${dish.veg_type}`;
      copy.append(name, meta);
      const add = document.createElement("button");
      add.type = "button";
      add.textContent = "+ ADD";
      add.addEventListener("click", async () => {
        try {
          state.currentGroup = await api(`/api/groups/${encodeURIComponent(state.currentGroup.share_code)}/items`, { method: "POST", body: JSON.stringify({ dish_id: dish.id, quantity: 1 }) });
          renderGroup();
          await loadGroupMenu();
        } catch (error) { $("group-error").textContent = error.message; }
      });
      row.append(copy, add);
      host.append(row);
    }
    renderGroup();
  } catch (error) { $("group-error").textContent = error.message; }
}

async function checkoutGroup() {
  if (!state.currentGroup) return;
  try {
    const result = await api(`/api/groups/${encodeURIComponent(state.currentGroup.share_code)}/checkout`, { method: "POST", body: "{}" });
    renderCart(result.cart);
    const preview = await api("/api/orders/preview", { method: "POST" });
    appendPreviewMessage(preview);
    closeModal($("group-modal"));
    toast("Group order loaded for host review");
  } catch (error) { $("group-error").textContent = error.message; }
}

function showProfileModal() {
  if (!state.profile) { showAuth(); return; }
  const host = $("profile-summary");
  host.replaceChildren();
  const rows = [["CITY", state.profile.city], ["DIET", state.profile.diet], ["ALLERGENS", (state.profile.allergens || []).join(", ") || "None listed"], ["BUDGET", money(state.profile.budget)], ["ADDRESS", state.profile.address || "Not set"]];
  for (const [label, value] of rows) {
    const row = document.createElement("div"); row.className = "profile-row";
    const left = document.createElement("span"); left.textContent = label;
    const right = document.createElement("span"); right.textContent = value;
    row.append(left, right); host.append(row);
  }
  refreshSwiggyStatus();
  showModal("profile-modal");
}

function swiggyPayload(result) {
  if (result?.success === false) throw new Error(result.error?.message || "Swiggy request failed.");
  return result?.data && typeof result.data === "object" ? result.data : result;
}

async function refreshSwiggyStatus() {
  const status = $("swiggy-status");
  if (!status || !state.profile) return;
  status.textContent = "Checking Swiggy connection availability…";
  $("swiggy-connect").hidden = true;
  $("swiggy-disconnect").hidden = true;
  $("swiggy-browser").hidden = true;
  try {
    const result = await api("/api/swiggy/status");
    status.textContent = result.message;
    $("swiggy-connect").hidden = !result.available || result.connected;
    $("swiggy-disconnect").hidden = !result.connected;
    if (result.connected) {
      $("swiggy-browser").hidden = false;
      await loadSwiggyAddresses();
    }
  } catch (error) {
    status.textContent = `Swiggy status unavailable. ${error.message}`;
  }
}

async function loadSwiggyAddresses(append = false) {
  const select = $("swiggy-address");
  const results = $("swiggy-results");
  const menu = $("swiggy-menu");
  if (!append) {
    state.swiggyAddressPage = 1;
    select.replaceChildren(new Option("Loading saved Swiggy addresses…", ""));
  }
  results.replaceChildren();
  menu.replaceChildren();
  try {
    const response = await api(`/api/swiggy/addresses?page=${state.swiggyAddressPage}`);
    const data = swiggyPayload(response);
    const addresses = data.addresses || [];
    const resolution = data.resolution || {};
    const pagination = data.pagination || {};
    const knownTotal = Number(pagination.total ?? addresses.length);
    const selectedId = select.value;
    const options = append ? [...select.options] : [];
    if (!append && knownTotal !== 1) options.push(new Option(addresses.length ? "Choose a delivery address" : "No saved Swiggy addresses", ""));
    for (const address of addresses) {
      if (options.some((option) => option.value === address.id)) continue;
      const label = [address.addressCategory || address.addressTag, address.addressLine].filter(Boolean).join(" · ") || "Saved address";
      options.push(new Option(label, address.id));
    }
    select.replaceChildren(...options);
    if (selectedId && [...select.options].some((option) => option.value === selectedId)) select.value = selectedId;
    else if (!append && knownTotal === 1 && addresses.length === 1) select.value = addresses[0].id;
    else if (!append && (resolution.resolutionSource === "explicit_user_address" || resolution.resolutionSource === "user_selected_address")) select.value = resolution.defaultAddressId || "";
    else if (!append) select.value = "";
    $("swiggy-address-more").hidden = !pagination.hasMore;
    if (!knownTotal) {
      results.textContent = "Add a delivery address to your Swiggy account, then reconnect or refresh this panel.";
    } else if (knownTotal > 1 && !select.value) {
      results.textContent = "Choose a saved address before searching. Swiggy marked its first result as a suggestion, so Genie is waiting for your choice.";
    }
  } catch (error) {
    select.replaceChildren(new Option("Unable to load Swiggy addresses", ""));
    results.textContent = error.message;
  }
}

async function searchSwiggyRestaurants() {
  const addressId = $("swiggy-address").value;
  const query = $("swiggy-query").value.trim();
  const results = $("swiggy-results");
  const menu = $("swiggy-menu");
  menu.replaceChildren();
  if (!addressId) { results.textContent = "Choose a Swiggy delivery address first."; return; }
  if (!query) { results.textContent = "Enter a restaurant, dish, or cuisine to search."; return; }
  results.textContent = "Searching Swiggy restaurants…";
  try {
    const response = await api("/api/swiggy/restaurants/search", { method: "POST", body: JSON.stringify({ address_id: addressId, query }) });
    const data = swiggyPayload(response);
    const restaurants = data.restaurants || [];
    results.replaceChildren();
    if (!restaurants.length) { results.textContent = "No restaurants were returned for this query."; return; }
    for (const restaurant of restaurants) {
      const row = document.createElement("article");
      row.className = "swiggy-result";
      const name = document.createElement("strong");
      name.textContent = restaurant.name || "Swiggy restaurant";
      const details = document.createElement("small");
      const status = restaurant.availabilityStatus || "STATUS UNKNOWN";
      details.textContent = [status, restaurant.areaName, restaurant.distanceKm != null ? `${restaurant.distanceKm} km` : "", restaurant.deliveryTimeMinutes != null ? `${restaurant.deliveryTimeMinutes} min` : "", restaurant.avgRating != null ? `★ ${restaurant.avgRating}` : ""].filter(Boolean).join(" · ");
      row.append(name, details);
      if (restaurant.id && status.toUpperCase() === "OPEN") {
        const browse = document.createElement("button");
        browse.type = "button";
        browse.textContent = "Browse menu";
        browse.setAttribute("aria-label", `Browse ${restaurant.name || "restaurant"} menu`);
        browse.addEventListener("click", () => loadSwiggyMenu(restaurant.id, restaurant.name || "restaurant"));
        row.append(browse);
      }
      results.append(row);
    }
  } catch (error) { results.textContent = error.message; }
}

async function loadSwiggyMenu(restaurantId, restaurantName) {
  const menu = $("swiggy-menu");
  const addressId = $("swiggy-address").value;
  menu.textContent = `Loading ${restaurantName} menu…`;
  try {
    const response = await api("/api/swiggy/menu", { method: "POST", body: JSON.stringify({ address_id: addressId, restaurant_id: restaurantId }) });
    const data = swiggyPayload(response);
    menu.replaceChildren();
    const title = document.createElement("strong");
    title.textContent = `${data.restaurant?.name || restaurantName} · menu preview`;
    menu.append(title);
    for (const category of data.categories || []) {
      const group = document.createElement("article");
      group.className = "swiggy-result";
      const heading = document.createElement("strong");
      heading.textContent = category.title || "Menu";
      group.append(heading);
      const items = category.items || (category.subcategories || []).flatMap((sub) => sub.items || []);
      for (const item of items.slice(0, 10)) {
        const line = document.createElement("small");
        line.textContent = `${item.name || "Menu item"}${item.price != null ? ` · ${money(item.price)}` : ""}${item.isVeg === true ? " · Veg" : item.isVeg === false ? " · Non-veg" : " · Diet data unavailable"}${item.inStock === 0 || item.inStock === false ? " · Out of stock" : ""}`;
        group.append(line);
      }
      menu.append(group);
    }
    if (!(data.categories || []).length) menu.append(document.createTextNode("No menu categories were returned."));
  } catch (error) { menu.textContent = error.message; }
}

async function connectSwiggy() {
  const button = $("swiggy-connect");
  button.disabled = true;
  try {
    const result = await api("/api/swiggy/connect", { method: "POST" });
    location.assign(result.authorization_url);
  } catch (error) {
    $("swiggy-status").textContent = error.message;
    button.disabled = false;
  }
}

async function disconnectSwiggy() {
  const button = $("swiggy-disconnect");
  button.disabled = true;
  try {
    await api("/api/swiggy/disconnect", { method: "POST" });
    await refreshSwiggyStatus();
    toast("Swiggy disconnected");
  } catch (error) { $("swiggy-status").textContent = error.message; }
  finally { button.disabled = false; }
}

async function editProfile() {
  const form = $("profile-edit-form");
  state.pendingProfileCoordinates = null;
  $("profile-location-status").textContent = Number.isFinite(state.profile.latitude) && Number.isFinite(state.profile.longitude)
    ? "A precise ETA location is already saved. Press to update it."
    : "Optional. Browser permission is requested only when pressed.";
  form.elements.city.value = state.profile.city;
  form.elements.address.value = state.profile.address || "";
  form.elements.diet.value = state.profile.diet;
  form.elements.budget.value = state.profile.budget;
  form.elements.allergens.value = (state.profile.allergens || []).join(", ");
  form.hidden = !form.hidden;
}

async function submitProfileEdit(event) {
  event.preventDefault();
  const data = Object.fromEntries(new FormData(event.currentTarget).entries());
  data.budget = Number(data.budget);
  data.allergens = String(data.allergens || "").split(",").map((value) => value.trim()).filter(Boolean);
  if (state.pendingProfileCoordinates) Object.assign(data, state.pendingProfileCoordinates);
  try {
    const profile = await api("/api/profile", { method: "PATCH", body: JSON.stringify(data) });
    showProfile(profile);
    showProfileModal();
    toast("Preferences updated");
  } catch (error) { toast(error.message); }
}

async function submitAuth(event) {
  event.preventDefault();
  const form = new FormData(event.currentTarget);
  const data = Object.fromEntries(form.entries());
  const path = state.authMode === "login" ? "/api/auth/login" : "/api/auth/signup";
  if (state.authMode === "signup") {
    data.budget = Number(data.budget || 500);
    data.allergens = String(data.allergens || "").split(",").map((value) => value.trim()).filter(Boolean);
    if (state.signupCoordinates) Object.assign(data, state.signupCoordinates);
  }
  try {
    const result = await api(path, { method: "POST", body: JSON.stringify(data) });
    if (result.token) { state.token = result.token; sessionStorage.setItem("tg_token", result.token); }
    state.profile = result.user;
    showProfile(result.user);
    closeModal($("auth-modal"));
    await tryJoinDeepLink();
    toast(`Welcome, ${result.user.display_name}`);
  } catch (error) { $("auth-error").textContent = error.message; }
}

function requestDeviceLocation(statusId, target) {
  const status = $(statusId);
  if (!navigator.geolocation) {
    status.textContent = "This browser does not support location. ETA will use your city center.";
    return;
  }
  status.textContent = "Waiting for browser location permission…";
  navigator.geolocation.getCurrentPosition(
    ({ coords }) => {
      const coordinates = { latitude: Number(coords.latitude), longitude: Number(coords.longitude) };
      if (!Number.isFinite(coordinates.latitude) || !Number.isFinite(coordinates.longitude)) {
        status.textContent = "The browser returned an invalid location. ETA will use your city center.";
        return;
      }
      if (target === "signup") state.signupCoordinates = coordinates;
      else state.pendingProfileCoordinates = coordinates;
      status.textContent = "Location ready. It will be saved to your Twiggy profile for ETA estimates.";
    },
    (error) => {
      const reason = error.code === 1 ? "Permission was declined" : error.code === 3 ? "Location request timed out" : "Location is unavailable";
      status.textContent = `${reason}. ETA will use your city center.`;
    },
    { enableHighAccuracy: false, timeout: 10000, maximumAge: 300000 },
  );
}

async function launchDemo() {
  try {
    const result = await api("/api/eval/token", { method: "POST", body: JSON.stringify({ diet: "veg", allergens: ["peanut"], city: "Bengaluru", budget: 600 }) });
    state.token = result.token;
    sessionStorage.setItem("tg_token", result.token);
    await loadProfile();
    closeModal($("auth-modal"));
    await tryJoinDeepLink();
    toast("Demo profile ready · peanut restriction on");
  } catch (error) { $("auth-error").textContent = error.message; toast(error.message); }
}

async function tryJoinDeepLink() {
  const code = new URLSearchParams(location.search).get("group");
  if (!code || !state.profile) return;
  try {
    state.currentGroup = await api(`/api/groups/${encodeURIComponent(code)}/join`, { method: "POST", body: "{}" });
    renderGroup(); showModal("group-modal"); await loadRestaurantChoices();
  } catch (error) { toast(error.message); }
}

async function loadOrders() {
  if (!state.profile) { showAuth(); return; }
  try {
    const response = await api("/api/orders");
    const { wrapper } = createMessage("assistant", response.orders?.length ? `You have ${response.orders.length} recent order${response.orders.length === 1 ? "" : "s"}.` : "There are no orders in your history yet.");
    for (const order of response.orders || []) appendOrderCard(wrapper, order);
  } catch (error) { toast(error.message); }
}

$("auth-open").addEventListener("click", showAuth);
$("landing-demo").addEventListener("click", launchDemo);
$("landing-signin").addEventListener("click", showAuth);
$("new-chat").addEventListener("click", () => { state.sessionId = null; sessionStorage.removeItem("tg_session_id"); $("message-list").replaceChildren(); $("welcome-block").hidden = false; $("topbar-title").textContent = "NEW ORDER"; setJourneyStage("craving"); });
$("profile-button").addEventListener("click", showProfileModal);
$("orders-button").addEventListener("click", loadOrders);
$("login-tab").addEventListener("click", () => setAuthMode("login"));
$("signup-tab").addEventListener("click", () => setAuthMode("signup"));
$("auth-tabs").addEventListener("keydown", (event) => {
  if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
  event.preventDefault();
  const mode = event.key === "ArrowRight"
    ? (state.authMode === "login" ? "signup" : "login")
    : (state.authMode === "signup" ? "login" : "signup");
  setAuthMode(mode);
  $(`${mode}-tab`).focus();
});
$("signup-use-location").addEventListener("click", () => requestDeviceLocation("signup-location-status", "signup"));
$("auth-form").addEventListener("submit", submitAuth);
$("demo-button").addEventListener("click", launchDemo);
$("signout-button").addEventListener("click", async () => { try { await api("/api/auth/logout", { method: "POST" }); } catch {} state.token = null; sessionStorage.removeItem("tg_token"); sessionStorage.removeItem("tg_session_id"); closeModal($("profile-modal")); closeModal($("auth-modal")); $("message-list").replaceChildren(); $("welcome-block").hidden = false; setJourneyStage("craving"); showGuestLanding(); });
$("edit-profile-button").addEventListener("click", editProfile);
$("swiggy-connect").addEventListener("click", connectSwiggy);
$("swiggy-disconnect").addEventListener("click", disconnectSwiggy);
$("swiggy-search").addEventListener("click", searchSwiggyRestaurants);
$("swiggy-address-more").addEventListener("click", () => { state.swiggyAddressPage += 1; loadSwiggyAddresses(true); });
$("swiggy-query").addEventListener("keydown", (event) => { if (event.key === "Enter") { event.preventDefault(); searchSwiggyRestaurants(); } });
$("swiggy-address").addEventListener("change", () => { $("swiggy-results").replaceChildren(); $("swiggy-menu").replaceChildren(); });
$("profile-use-location").addEventListener("click", () => requestDeviceLocation("profile-location-status", "profile"));
$("profile-edit-form").addEventListener("submit", submitProfileEdit);
$("chat-form").addEventListener("submit", (event) => { event.preventDefault(); sendChat($("chat-input").value); });
$("chat-input").addEventListener("input", (event) => { event.target.style.height = "auto"; event.target.style.height = `${Math.min(event.target.scrollHeight, 120)}px`; $("send-button").disabled = !event.target.value.trim() || !state.profile; });
$("chat-input").addEventListener("keydown", (event) => { if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); $("chat-form").requestSubmit(); } });
document.querySelectorAll("[data-prompt]").forEach((button) => button.addEventListener("click", () => sendChat(button.dataset.prompt)));
document.querySelectorAll("[data-close-modal]").forEach((button) => button.addEventListener("click", () => closeModal(button.closest(".modal-backdrop"))));
$("preview-button").addEventListener("click", reviewCart);
$("cart-refresh").addEventListener("click", refreshCart);
$("clear-cart").addEventListener("click", async () => { try { renderCart(await api("/api/cart", { method: "DELETE" })); toast("Cart cleared"); } catch (error) { toast(error.message); } });
$("mobile-cart-toggle").addEventListener("click", () => {
  const open = $("cart-panel").classList.toggle("open");
  $("mobile-cart-toggle").setAttribute("aria-expanded", String(open));
});
$("cart-close").addEventListener("click", () => {
  $("cart-panel").classList.remove("open");
  $("mobile-cart-toggle").setAttribute("aria-expanded", "false");
});
$("language-select").value = state.language;
$("voice-output").checked = state.voiceOutput;
$("language-select").addEventListener("change", (event) => {
  window.TwiggySpeech?.stop();
  if (window.TwiggySpeech?.listening()) window.TwiggySpeech.stopListening();
  state.language = event.target.value;
  localStorage.setItem("tg_language", state.language);
});
$("voice-output").addEventListener("change", (event) => {
  state.voiceOutput = event.target.checked;
  localStorage.setItem("tg_voice_output", String(state.voiceOutput));
  if (!state.voiceOutput) window.TwiggySpeech?.stop();
});
$("speech-voice-select").addEventListener("change", (event) => { state.voiceName = event.target.value; localStorage.setItem("tg_voice_name", state.voiceName); });
$("speech-preview").addEventListener("click", () => {
  const samples = {
    en: "Hi, I’m Genie. Tell me what you’re craving, and I’ll help you find something delicious.",
    hi: "नमस्ते! मैं Genie हूँ। बताइए, आज क्या खाने का मन है?",
    hinglish: "Namaste! Main Genie hoon. Bataiye, aaj kya khane ka mann hai?",
  };
  window.TwiggySpeech?.playNow(samples[state.language] || samples.en, { language: state.language, voiceName: state.voiceName });
});
$("speech-pause").addEventListener("click", () => {
  if (window.TwiggySpeech?.isPaused()) {
    window.TwiggySpeech?.resume();
    $("speech-pause").textContent = "Pause";
  } else {
    window.TwiggySpeech?.pause();
    $("speech-pause").textContent = "Resume";
  }
});
$("speech-stop").addEventListener("click", () => {
  window.TwiggySpeech?.stop();
  $("speech-pause").textContent = "Pause";
});
$("voice-input").addEventListener("click", toggleVoiceInput);
refreshSpeechVoices();
window.speechSynthesis?.addEventListener?.("voiceschanged", refreshSpeechVoices);
updateVoiceCapabilityNotice();
$("group-open").addEventListener("click", openGroupModal);
$("group-create").addEventListener("click", createGroup);
$("group-join").addEventListener("click", joinGroup);
$("group-checkout").addEventListener("click", checkoutGroup);
$("group-copy").addEventListener("click", async () => { if (!state.currentGroup) return; const url = `${location.origin}/?group=${encodeURIComponent(state.currentGroup.share_code)}`; try { await navigator.clipboard.writeText(url); toast("Group link copied"); } catch { prompt("Copy this group link", url); } });

setJourneyStage("craving");
loadProfile().then((ok) => {
  if (!ok) { showGuestLanding(); return; }
  tryJoinDeepLink();
  const swiggyResult = new URLSearchParams(location.search).get("swiggy");
  if (swiggyResult) {
    history.replaceState(null, "", location.pathname);
    showProfileModal();
    toast(swiggyResult === "connected" ? "Swiggy account connected" : "Swiggy connection was cancelled");
  }
});
