-- SPDX-License-Identifier: Apache-2.0
local levels = {
    "cd42acd0-acca-5b29-af88-a61963145f8e",
    "3aec1353-1272-5ada-8c26-134d3dde6e0e",
    "f662d037-7d1d-59be-8b58-db0565ac90d5",
}
local forms = {"cube", "tetrahedron", "octahedron", "dodecahedron", "icosahedron", "football"}
local reaches = {5.12, 3.84, 5.12, 7.168, 11.264, 5.12}
local heights = {1.28, .64, 1.28, 1.792, 2.816, 1.28}
local torque = {15.68,6.65,19.6,142.56,103.95,10.4}
local footHeight = {0.57,0.19984,0.45456,0.99537,1.71851,0.71519}
local supportReach = {1.04495,0.64451,0.845,1.315,2.225,0.795}
local speed = {9,9,9,2.7,4.8,9}
local response = {.16, .11, .13, 3.0, 2.0, .06}
local footballMass = .55

local function formSource(form)
    return kagami.find(forms[form + 1] .. "-form")
end

local function headingPose(heading)
    return {0, math.sin(heading / 2), 0, math.cos(heading / 2)}
end

local function hideBodies(name, count)
    for i = 1, count do
        local shape = kagami.find(name .. " body " .. i)
        if shape then
            kagami.teleport(shape, {position = {0, -200, 0}})
        end
    end
end

local function openDoor(index, keyed, progress)
    if index == 0 then
        return
    end
    local name = "Unity door " .. index
    local door = kagami.find(name)
    local data = kagami.get(door, "ScriptState").values
    if data[1] ~= 0 or (data[5] ~= 0 and (not keyed or progress[4] == 0)) then
        return
    end
    if data[5] ~= 0 then
        progress[4] = 0
    end
    data[1] = 1
    kagami.set(door, "ScriptState", {values = data})
    kagami.set(door, "Transform", {position = {data[2], data[3], data[4]}})
    hideBodies(name, data[6])
end

local function collect(kind, index)
    local name = "Unity " .. kind .. " " .. index
    local entity = kagami.find(name)
    local data = kagami.get(entity, "ScriptState").values
    if data[1] ~= 0 then
        return false
    end
    data[1] = 1
    kagami.set(entity, "ScriptState", {values = data})
    kagami.set(entity, "Transform", {position = {0,-200,0}})
    hideBodies(name, data[6])
    return true
end

local function point(index)
    return kagami.get(kagami.find("Unity chute point " .. index), "Transform").position
end

local function guideDescent(self, route, position)
    local data = kagami.get(kagami.find("Unity chute"), "ScriptState").values
    local foot = {position[1], position[2] - .47, position[3]}
    local velocity = kagami.body_velocity(self).linear
    local tip = point(data[1])
    local gain = footballMass * kagami.dt
    if route[8] ~= 0 or (route[7] >= data[1] - 5 and foot[2] < tip[2] - .38) then
        route[8] = 1
        local x = (data[2] - foot[1]) * 13 - velocity[1] * 7
        local z = (data[4] - foot[3]) * 13 - velocity[3] * 7
        local limit = math.max(1, math.sqrt(x ^ 2 + z ^ 2) / 35)
        kagami.impulse(self, {gain * x / limit,0,gain * z / limit})
        return
    end
    local closest, center, tangent = math.huge, nil, nil
    for i = math.max(1, route[7] - 1), math.min(data[1] - 1, route[7] + 4) do
        local a, b = point(i), point(i + 1)
        local dx, dy, dz = b[1] - a[1], b[2] - a[2], b[3] - a[3]
        local share = math.clamp(((foot[1] - a[1]) * dx + (foot[2] - a[2]) * dy
            + (foot[3] - a[3]) * dz) / (dx ^ 2 + dy ^ 2 + dz ^ 2), 0, 1)
        local candidate = {a[1] + dx * share, a[2] + dy * share, a[3] + dz * share}
        local error = (candidate[1] - foot[1]) ^ 2 + (candidate[2] - foot[2]) ^ 2
            + (candidate[3] - foot[3]) ^ 2
        if error < closest then
            closest, center, tangent = error, candidate, {dx,dy,dz}
        end
    end
    if closest > 2.4 ^ 2 then
        return
    end
    while route[7] < data[1] - 1 do
        local a, b = point(route[7]), point(route[7] + 1)
        local advance = (foot[1] - b[1]) * (b[1] - a[1]) + (foot[2] - b[2]) * (b[2] - a[2])
            + (foot[3] - b[3]) * (b[3] - a[3])
        if advance < 0 then break end
        route[7] += 1
    end
    local norm = math.sqrt(tangent[1] ^ 2 + tangent[3] ^ 2)
    if norm < .001 then return end
    local x, z = tangent[1] / norm, tangent[3] / norm
    local along = math.clamp((6.5 - velocity[1] * x - velocity[3] * z) * 5, -22, 22)
    local across = math.clamp(((center[1] - foot[1]) * z - (center[3] - foot[3]) * x) * 28
        - (velocity[1] * z - velocity[3] * x) * 7, -24, 24)
    kagami.impulse(self, {gain * (x * along + z * across),0,gain * (z * along - x * across)})
end

function tick(self)
    local state = kagami.get(self, "ScriptState").values
    local progressEntity = kagami.find("Unity progress")
    local progress = kagami.get(progressEntity, "ScriptState").values
    local routeEntity = kagami.find("Unity route")
    local route = kagami.get(routeEntity, "ScriptState").values
    local position = kagami.get(self, "Transform").position
    local attempt = kagami.find("Unity attempts")
    local counter = kagami.get(attempt, "ScriptState").values
    local overview = kagami.find("Unity overview")
    if kagami.pressed(1) then
        kagami.load_level(levels[progress[1] + 1])
        return
    end
    if kagami.pressed(4) then
        local visible = kagami.get(overview, "VirtualCamera").active
        kagami.set(overview, "VirtualCamera", {active = 1 - visible})
    end
    if progress[8] ~= 0 then
        if kagami.pressed(2) and progress[1] < 2 then
            kagami.load_level(levels[progress[1] + 2])
        end
        return
    end
    if position[2] < -28 or counter[2] ~= 0 then
        kagami.teleport(self, {position = {state[2], state[3] + footHeight[state[7]+1] - .56, state[4]},
                              rotation = headingPose(state[5])})
        counter[1] += 1
        counter[2] = 0
        kagami.set(attempt, "ScriptState", {values = counter})
        state[1], state[6], state[8] = state[5], 0, 48
        progress[3] = progress[2] + 1
        route[1], route[5], route[7], route[8] = 0, 0, 0, 0
        if progress[1] == 2 and route[6] ~= 0 then
            local hatch = kagami.find("Unity lift hatch")
            local anchor = kagami.get(hatch, "ScriptState").values
            if state[3] < anchor[2] then
                route[6] = 0
                kagami.teleport(hatch, {position = {anchor[1],-200,anchor[3]}})
            end
        end
        kagami.set(routeEntity, "ScriptState", {values = route})
        kagami.set(progressEntity, "ScriptState", {values = progress})
        kagami.set(self, "ScriptState", {values = state})
        return
    end

    local onGround, turf, checkpoint, converter = false, false, nil, nil
    local touched = {}
    local cable, cableDistance, steel = nil, math.huge, false
    for _, contact in kagami.contacts(self) do
        if contact.phase ~= "Exit" then
            onGround = onGround or (not contact.sensor and contact.normal[2] < -.3)
            steel = steel or (not contact.sensor and contact.surface == "SlipperySteel")
            local component = kagami.get(contact.id, "ScriptState")
            if component ~= nil then
                local zone = component.values
                local kind = zone[1]
                if kind == 1 and contact.phase == "Enter" then checkpoint = zone end
                if kind == 2 then converter = zone[2] end
                if kind == 3 then turf = true end
                if kind == 19 then
                    local dx, dz = position[1] - zone[3], position[3] - zone[5]
                    local distance = dx*dx + dz*dz
                    if distance < cableDistance then cable, cableDistance = zone, distance end
                else touched[kind] = zone end
            end
        end
    end
    if touched[18] then
        counter[2] = 1
        kagami.set(attempt,"ScriptState",{values=counter})
    end
    if touched[4] and progress[4] == 0 and collect("key", touched[4][2]) then
        progress[4] = 1
    end
    if touched[15] and collect("relic", touched[15][2]) then
        local entity = kagami.find("Unity relics")
        local record = kagami.get(entity, "ScriptState").values
        record[1] += 1
        kagami.set(entity, "ScriptState", {values = record})
    end
    if touched[14] and progress[4] ~= 0 then
        openDoor(touched[14][2], true, progress)
    end
    if touched[5] and state[7] == 0 then
        progress[5] = 1
        openDoor(touched[5][2], false, progress)
    end
    if touched[6] and progress[5] ~= 0 and state[7] == 3 then
        progress[6] = 1
        openDoor(touched[6][2], false, progress)
    end
    if touched[7] and progress[6] ~= 0 and state[7] == 4 then
        progress[7] = 1
    end
    if touched[8] and state[7] == 1 then route[1] = 1 end
    if touched[9] and state[7] == 1 and route[1] ~= 0 then progress[7] = 1 end
    if touched[10] and state[7] == 5 then
        local door = kagami.find("Unity door " .. touched[10][2])
        if kagami.get(door, "ScriptState").values[1] ~= 0 then
            local hatch = kagami.find("Unity lift hatch")
            local data = kagami.get(hatch, "ScriptState").values
            if position[2] > data[2] + .53 and route[6] == 0 then
                kagami.teleport(hatch, {position = {data[1],data[2],data[3]}})
                route[6] = 1
            elseif onGround and route[6] ~= 0 then
                route[2] = 1
            end
        end
    end
    if touched[11] and onGround and state[7] == 3 then route[3] = 1 end
    if touched[12] and state[7] == 5 and route[5] == 0
        and kagami.body_velocity(self).linear[2] < 0 then
        route[4], route[5], route[7] = 1, 1, 1
    end
    if route[5] ~= 0 then
        guideDescent(self, route, position)
    end
    if touched[13] and onGround then
        local ready = if progress[1] == 2 then
            state[7] == 5 and route[2] ~= 0 and route[3] ~= 0 and route[4] ~= 0
            else progress[5] ~= 0 and progress[7] ~= 0
        if ready then progress[8] = 1 end
    end
    if not onGround and (kagami.axis(0) ~= 0 or kagami.axis(1) ~= 0 or kagami.pressed(0)) then
        local support = kagami.raycast(position, {0,-1,0}, supportReach[state[7]+1], {groups = 1, ignore = self})
        onGround = support ~= nil and support.normal[2] > .3
    end
    if checkpoint and onGround then
        state[2], state[3], state[4], state[5] =
            checkpoint[3], checkpoint[4], checkpoint[5], checkpoint[6]
        progress[2] = state[7]
    end
    if progress[3] > 0 then
        local target = progress[3] - 1
        local changing = target ~= state[7]
        if not changing or kagami.copy_body_form(self, formSource(target)) then
            state[7], state[8], progress[3] = target, 48, 0
            -- Only a real form copy queues a pose change; turning waits until the next tick.
            if changing then onGround = false end
        end
    elseif onGround and converter ~= nil and kagami.pressed(0) then
        local form = state[7]
        local target = converter
        if target == -1 then
            target = if form == 0 then 1 else 0
        elseif target == -2 then
            target = if form == 0 then 3 elseif form == 3 then 4 else 0
        end
        if form ~= target then
            local ground = kagami.raycast(position, {0,-1,0}, supportReach[form+1], {groups = 1, ignore = self})
            local footY = if ground then ground.position[2] else position[2] - footHeight[form+1]
            kagami.teleport(self, {position = {position[1], math.max(position[2]+.18, footY+footHeight[target+1]+.12), position[3]},
                                  rotation = headingPose(state[1])})
            progress[3] = target + 1
            onGround = false
        end
    end
    local form = state[7] + 1
    local aiming = turf and onGround and form == 6
    if onGround and route[5] == 0 then
        local turn = -kagami.axis(1) * 1.65 * kagami.dt
        local velocity = kagami.body_velocity(self)
        if form == 6 and cable and steel then
            local tx, tz = cable[6], cable[8]
            local norm = math.sqrt(tx*tx + tz*tz)
            tx, tz = tx/norm, tz/norm
            if -math.sin(state[1])*tx - math.cos(state[1])*tz < 0 then tx,tz=-tx,-tz end
            local sx, sz = tz, -tx
            local offset = (position[1]-cable[3])*sx + (position[3]-cable[5])*sz
            local lateral = velocity.linear[1]*sx + velocity.linear[3]*sz
            local right = math.cos(state[1])*sx - math.sin(state[1])*sz
            local correction = 5.5*kagami.axis(1)*math.sign(right) - 6.5*lateral - math.clamp(offset*32,-7,7)
            local impulse = footballMass * kagami.dt * correction
            kagami.impulse(self,{sx*impulse,0,sz*impulse})
            local desired = math.atan2(-tx,-tz)
            local error = (desired-state[1]+math.pi)%(2*math.pi)-math.pi
            state[1]=(state[1]+math.clamp(error,-1.65*kagami.dt,1.65*kagami.dt))%(2*math.pi)
        elseif turn ~= 0 and (form == 6 or kagami.turn_body(self, turn)) then
            state[1] = (state[1] + turn) % (2 * math.pi)
        end
        if aiming then
            state[8] = math.clamp(state[8] + kagami.axis(2) * 60 * kagami.dt, 0, 90)
        end
        if aiming and kagami.pressed(3) then
            local angle = math.rad(state[8])
            local launchSpeed = math.sqrt(9.81 * 20)
            local horizontal = launchSpeed * math.cos(angle)
            kagami.impulse(self, {
                footballMass * (-math.sin(state[1]) * horizontal - velocity.linear[1]),
                footballMass * (launchSpeed * math.sin(angle) - velocity.linear[2]),
                footballMass * (-math.cos(state[1]) * horizontal - velocity.linear[3]),
            })
        elseif kagami.held(5) then
            kagami.impulse(self, {-.9 * velocity.linear[1], 0, -.9 * velocity.linear[3]})
        else
            local x, z = -math.cos(state[1]), math.sin(state[1])
            local along = x * velocity.angular[1] + z * velocity.angular[3]
            local cap = torque[form] * kagami.dt
            local drive = math.clamp((speed[form] * kagami.axis(0) - along) * response[form], -cap, cap)
            kagami.angular_impulse(self, {x * drive, 0, z * drive})
        end
    end
    if kagami.pressed(6) then
        state[6] = 0
    elseif not aiming then
        state[6] = (state[6] + kagami.axis(2) * math.rad(100) * kagami.dt) % (2 * math.pi)
    end
    local reach, height = reaches[form], heights[form]
    kagami.set(kagami.find("Unity follow camera"), "CameraRig", {
        yaw = state[1] + state[6], pitch = math.atan2(height, reach),
        distance = math.sqrt(height ^ 2 + reach ^ 2),
    })
    local hud = kagami.find("Unity view")
    local view = kagami.get(hud,"ScriptState").values
    view[1] = if aiming then 1 else 0
    view[2] = math.floor(state[8] + .5)
    view[3] = if progress[8] ~= 0 and progress[1] < 2 then 1 else 0
    kagami.set(hud,"ScriptState",{values=view})
    kagami.set(routeEntity, "ScriptState", {values = route})
    kagami.set(progressEntity, "ScriptState", {values = progress})
    kagami.set(self, "ScriptState", {values = state})
end
