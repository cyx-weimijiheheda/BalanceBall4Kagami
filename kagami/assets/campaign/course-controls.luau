-- SPDX-License-Identifier: Apache-2.0
local FIRST = "ae884d96-b5d9-425a-9d72-d6adc5e80001"
local SECOND = "ae884d96-b5d9-425a-9d72-d6adc5e80002"
local THIRD = "cc217505-cbae-4aaf-875a-52097cc4cc86"
local FORM, RESTART, USE, LAUNCH, OVERVIEW, BRAKE, CENTER = 0, 1, 2, 3, 4, 5, 6
local ROLLER, CUBE, FOOTBALL, TETRA, OCTA, DODECA, ICOSA = 0, 1, 2, 3, 4, 5, 6
local forms = {
    "roller-form", "cube-form", "football-form", "tetrahedron-form",
    "octahedron-form", "dodecahedron-form", "icosahedron-form",
}
local speedLimit = {9, 7, 9, 7, 8, 8, 9}
local torque = {24, 60, 24, 34, 43, 53, 46}
local response = {.06, .16, .06, .11, .13, .14, .10}
local defaultElevation = 48
local cameraReach = {5.12, 5.12, 5.12, 3.84, 5.12, 7.168, 11.264}
local cameraHeight = {1.28, 1.28, 1.28, .64, 1.28, 1.792, 2.816}
local footballMass = 4 / 3 * math.pi * 0.47 ^ 3 * 8.5

-- Entries are ordered checkpoints, never global hotkeys. Elevations are deck heights.
local courses = {
    {
        level = FIRST, next = SECOND, exit = -108,
        route = {
            {y = 1.8, z = -18, form = CUBE, gate = "course gate"},
            {y = 1.8, z = -23.5, form = TETRA},
            {y = 3.2, z = -82, form = FOOTBALL, speed = 13.6, land = -90},
            {x = 4.4, y = 3.2, z = -101, form = ROLLER},
        },
    },
    {
        level = SECOND, next = THIRD, exit = -151,
        route = {
            {y = 2, z = -22, form = CUBE, gate = "course gate"},
            {y = 2, z = -44, form = FOOTBALL, speed = 12.8, land = -51},
            {y = 2, z = -69, form = FOOTBALL, speed = 14.1, land = -77},
            {y = 2, z = -86, form = DODECA},
            {y = 5.7, z = -128, form = FOOTBALL, speed = 13.6, land = -136, permit = true},
            {x = -5, y = 5.7, z = -143, form = OCTA},
        },
    },
    {
        level = THIRD, exit = -202.5, finishForm = FOOTBALL,
        route = {
            {y = 5, z = -33, gate = "intake gate"},
            {y = 5, z = -64, form = CUBE, gate = "press gate"},
            {y = 5, z = -83, form = FOOTBALL, speed = 14.0, land = -90},
            {y = 5, z = -96, form = ICOSA},
            {y = 12, z = -122, form = FOOTBALL, speed = 18, land = -127, landingY = 18.55, gate = "descent gate", permit = true},
            {y = 3.7, z = -176, form = FOOTBALL, speed = 13.6, land = -184},
            {x = 6, y = 3.7, z = -191, form = OCTA},
            {x = 2.3, y = 3.7, z = -198.8, form = FOOTBALL},
        },
    },
}
local function near(position, station)
    return math.abs(position[1] - (station.x or 0)) < 2.05
        and math.abs(position[2] - station.y - 0.5) < 1.05
        and math.abs(position[3] - station.z) < 2.2
end

local function grounded(self)
    for _, contact in kagami.contacts(self) do
        if not contact.sensor and contact.phase ~= "Exit" and contact.normal[2] < -0.3 then
            return true
        end
    end
    return false
end

local function direction(yaw, elevation)
    local angle = math.rad(elevation)
    return {-math.sin(yaw) * math.cos(angle), math.sin(angle), -math.cos(yaw) * math.cos(angle)}
end

local function guide(position, vector, speed, canAim, station, form)
    local hud = kagami.find("form hud")
    local values = kagami.get(hud, "ScriptState").values
    local aims = if canAim then 1 else 0
    local roller = if station and station.form == ROLLER and form ~= ROLLER then 1 else 0
    local cube = if station and station.form == CUBE and form ~= CUBE then 1 else 0
    local football = if station and station.form == FOOTBALL and form ~= FOOTBALL then 1 else 0
    if values[4] ~= aims or values[5] ~= roller or values[6] ~= cube or values[7] ~= football then
        values[4], values[5], values[6], values[7] = aims, roller, cube, football
        kagami.set(hud, "ScriptState", {values = values})
    end
    local hullHud = kagami.find("hull hud")
    local hulls = kagami.get(hullHud, "ScriptState").values
    local changed = false
    for offset = 1, 4 do
        local shape = offset + 2
        local active = if shape == form then 1 else 0
        local target = if station and station.form == shape and form ~= shape then 1 else 0
        if hulls[offset] ~= active or hulls[offset + 4] ~= target then
            hulls[offset], hulls[offset + 4] = active, target
            changed = true
        end
    end
    if changed then
        kagami.set(hullHud, "ScriptState", {values = hulls})
    end
    for index = 1, 3 do
        local marker = kagami.find("aim marker " .. index)
        local time = 0.14 * index
        local point = if canAim then {
            position[1] + vector[1] * speed * time,
            position[2] + vector[2] * speed * time - 4.905 * time ^ 2,
            position[3] + vector[3] * speed * time,
        } else {0, -100, 0}
        kagami.set(marker, "Transform", {position = point})
    end
end

function tick(self)
    local guideEntity = kagami.find("guide")
    local progress = kagami.get(guideEntity, "ScriptState").values
    local level = progress[1]
    local course = courses[level]
    local state = kagami.get(self, "ScriptState").values
    if kagami.pressed(RESTART) then
        kagami.load_level(course.level)
        return
    end
    if kagami.pressed(OVERVIEW) then
        local overview = kagami.find("overview")
        kagami.set(overview, "VirtualCamera", {
            active = 1 - kagami.get(overview, "VirtualCamera").active,
        })
    end
    if state[6] ~= 0 then
        if course.next and kagami.pressed(USE) then
            kagami.load_level(course.next)
        end
        return
    end

    local position = kagami.get(self, "Transform").position
    local station = course.route[state[4] + 1]
    if position[2] < -9 then
        local retry = kagami.get(kagami.find("route retry " .. state[3]), "Transform").position
        kagami.teleport(self, {position = retry, rotation = {0, 0, 0, 1}})
        state[1], state[5], state[7], state[8] = 0, state[5] + 1, defaultElevation, 0
        local camera = kagami.find("camera")
        local orbit = kagami.get(camera, "ScriptState").values
        orbit[1], orbit[2] = 0, 0
        kagami.set(camera, "ScriptState", {values = orbit})
        kagami.set(self, "ScriptState", {values = state})
        return
    end

    local contact = grounded(self)
    if level == 3 and state[4] == 1 and contact
        and math.abs(position[1]) < 2.1 and math.abs(position[2] - 5.5) < .7
        and math.abs(position[3] + 54.9) < 1.4 then
        state[3] = 100
    end
    local isNear = station and near(position, station)
    local form = state[2]
    local oldPermit, oldHint = progress[7], progress[8]
    if contact and oldPermit == 0 then
        if level == 2 and state[4] == 4 and form == DODECA
            and math.abs(position[1]) < 1.75 and math.abs(position[2] - 6.15) < .7
            and math.abs(position[3] + 106) < 1 then
            progress[7] = 1
        elseif level == 3 and state[4] == 4 then
            local key = kagami.find("tower key")
            local point = kagami.get(key, "Transform").position
            if math.abs(position[1] - point[1]) < 1.3 and math.abs(position[2] - point[2]) < .75
                and math.abs(position[3] - point[3]) < 1.3 then
                progress[7] = 1
                kagami.set(key, "Transform", {position = {0, -80, 0}})
                kagami.teleport(kagami.find("filter return gate"), {position = {15.1, -80, -101.25}})
                kagami.teleport(kagami.find("filter key gate"), {position = {62.5, -80, -123}})
            end
        end
    end
    progress[8] = if station and station.permit and progress[7] == 0 then 1 else 0
    if progress[7] ~= oldPermit or progress[8] ~= oldHint then
        kagami.set(guideEntity, "ScriptState", {values = progress})
    end
    local elevation = if state[7] >= 0 then state[7] else defaultElevation
    local changing = state[7] < 0
    if changing then
        local replacement = -state[7] - 1
        if kagami.copy_body_form(self, kagami.find(forms[replacement + 1])) then
            state[2], form = replacement, replacement
        end
        state[7] = defaultElevation
    elseif contact and isNear and station.form and station.form ~= form and kagami.pressed(FORM) then
        -- Settle the old shape clear of the deck before replacing it on the next tick.
        -- A cube lying on an edge otherwise cannot always fit a new collider at the same pose.
        local heading = state[1]
        kagami.teleport(self, {
            position = {position[1], station.y + 0.66, position[3]},
            rotation = {0, math.sin(heading / 2), 0, math.cos(heading / 2)},
        })
        state[7] = -station.form - 1
        changing = true
    end

    local aiming = contact and isNear and station.speed and form == FOOTBALL and state[8] == 0
        and math.abs(position[1] - (station.x or 0)) <= 1.90
        and math.abs(position[3] - station.z) <= 1.69
        and (not station.permit or progress[7] ~= 0)
    if aiming then
        elevation = math.clamp(elevation + kagami.axis(2) * 60 * kagami.dt, 0, 90)
        state[7] = elevation
        state[3] = 2 * state[4] + 2
    end

    local yTurn = -kagami.axis(1) * 1.65 * kagami.dt
    if contact and not changing and yTurn ~= 0 and (form == FOOTBALL or kagami.turn_body(self, yTurn)) then
        state[1] = (state[1] + yTurn) % (2 * math.pi)
    end
    local aim = direction(state[1], elevation)

    if aiming and kagami.pressed(LAUNCH) then
        local velocity = kagami.body_velocity(self).linear
        kagami.impulse(self, {
            footballMass * (aim[1] * station.speed - velocity[1]),
            footballMass * (aim[2] * station.speed - velocity[2]),
            footballMass * (aim[3] * station.speed - velocity[3]),
        })
        state[8] = kagami.tick()
        aiming = false
    elseif station and state[8] ~= 0 then
        if contact and kagami.tick() - state[8] > 12 then
            if position[3] < station.land and position[2] > (station.landingY or station.y - 0.7) then
                if station.gate then
                    local gate = kagami.find(station.gate)
                    local p = kagami.get(gate, "Transform").position
                    kagami.teleport(gate, {position = {p[1], -60, p[3]}})
                end
                state[3], state[4], state[7], state[8] =
                    2 * state[4] + 3, state[4] + 1, defaultElevation, 0
            else
                state[8] = 0
            end
        end
    elseif contact and isNear and not changing and (station.form == nil or form == station.form)
        and not station.speed and (not station.gate or kagami.pressed(USE)) then
        if station.gate then
            local gate = kagami.find(station.gate)
            local p = kagami.get(gate, "Transform").position
            kagami.teleport(gate, {position = {p[1], -60, p[3]}})
        end
        state[3], state[4] = 2 * state[4] + 3, state[4] + 1
    elseif not station and contact and (not course.finishForm or form == course.finishForm)
        and position[3] < course.exit and math.abs(position[1]) < 5 then
        state[6] = 1
    end

    if contact and not changing and state[8] == 0 then
        local velocity = kagami.body_velocity(self)
        local wire = level == 3 and math.abs(position[1]) < .38 and math.abs(position[2] - 5.44) < .35
            and ((position[3] < -44 and position[3] > -53) or (position[3] < -57 and position[3] > -61))
        if wire then
            local sideways = math.clamp(-2.1 * position[1] - .42 * velocity.linear[1], -.24, .24)
            kagami.impulse(self, {sideways, 0, 0})
        end
        local angular = velocity.angular
        if kagami.held(BRAKE) then
            kagami.impulse(self, {-velocity.linear[1], 0, -velocity.linear[3]})
            kagami.angular_impulse(self, {-.10 * angular[1], -.10 * angular[2], -.10 * angular[3]})
        else
            local axis = kagami.axis(0)
            if axis ~= 0 then
                local x, zRoll = -math.cos(state[1]), math.sin(state[1])
                local along = x * angular[1] + zRoll * angular[3]
                local target = axis * (if wire then 3.3 else speedLimit[form + 1])
                local drive = torque[form + 1] * kagami.dt
                local gain = response[form + 1]
                local impulse = math.clamp((target - along) * gain, -drive, drive)
                kagami.angular_impulse(self, {x * impulse, 0, zRoll * impulse})
            end
        end
    end
    guide(position, aim, if station then station.speed else nil, aiming, if isNear then station else nil, form)
    local camera = kagami.find("camera")
    local orbit = kagami.get(camera, "ScriptState").values
    local cameraBlend = 1 - math.exp(-8 * kagami.dt)
    if kagami.pressed(CENTER) then
        orbit[1], orbit[2] = 0, state[1]
    else
        local delta = (state[1] - orbit[2] + math.pi) % (2 * math.pi) - math.pi
        orbit[2] = (orbit[2] + delta * cameraBlend) % (2 * math.pi)
        if not aiming and not (level == 3 and form == FOOTBALL)
            and not (contact and isNear and station.gate and kagami.pressed(USE)) then
            orbit[1] = (orbit[1] + kagami.axis(2) * math.rad(100) * kagami.dt) % (2 * math.pi)
        end
    end
    local reach, height = cameraReach[form + 1], cameraHeight[form + 1]
    orbit[3] = if orbit[3] == 0 then reach else orbit[3] + (reach - orbit[3]) * cameraBlend
    orbit[4] = if orbit[4] == 0 then height else orbit[4] + (height - orbit[4]) * cameraBlend
    local nearDescent = if level == 3 and state[4] == 5 and position[2] > 16
        then math.clamp((6 - math.abs(position[3] + 136)) / 3, 0, 1)
        else 0
    orbit[5] += (nearDescent - orbit[5]) * cameraBlend
    local orbitAngle = math.abs((orbit[1] + math.pi) % (2 * math.pi) - math.pi)
    local assist = orbit[5] * math.clamp(1 - orbitAngle / math.rad(25), 0, 1)
    local eyeHeight = orbit[4] + 1.65 * assist
    kagami.set(camera, "CameraRig", {
        yaw = orbit[2] + orbit[1],
        pitch = math.atan2(eyeHeight, orbit[3]),
        distance = math.sqrt(eyeHeight ^ 2 + orbit[3] ^ 2),
        lookOffset = {0, 0, -.95 * assist},
    })
    kagami.set(camera, "ScriptState", {values = orbit})
    kagami.set(self, "ScriptState", {values = state})
end
