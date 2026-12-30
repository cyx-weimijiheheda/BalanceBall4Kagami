-- SPDX-License-Identifier: Apache-2.0
local LEVEL = "cc217505-cbae-4aaf-875a-52097cc4cc86"
local ROLL, YAW = 0, 1
local FORM, RESTART, USE, LAUNCH, OVERVIEW, BRAKE = 0, 1, 2, 3, 4, 5

local checkpoints = {
    {0, 0.54, 6},
    {0, 5.54, -32},
    {0, 5.54, -64},
    {0, 5.54, -81.5},
    {0, 5.54, -95},
    {0, 12.54, -121},
}

local function openGate(name)
    local gate = kagami.find(name)
    local position = kagami.get(gate, "Transform").position
    position[2] -= 60
    kagami.teleport(gate, {position = position})
end

local function inReach(pose, y, z)
    return math.abs(pose.position[1]) < 2.0
        and math.abs(pose.position[2] - y) < 1.5
        and math.abs(pose.position[3] - z) < 2.4
end

function tick(self)
    if kagami.pressed(RESTART) then
        kagami.load_level(LEVEL)
        return
    end
    if kagami.pressed(OVERVIEW) then
        local camera = kagami.find("overview")
        kagami.set(camera, "VirtualCamera", {active = 1 - kagami.get(camera, "VirtualCamera").active})
    end
    local state = kagami.get(self, "ScriptState").values
    local pose = kagami.get(self, "Transform")
    local z = pose.position[3]
    if state[6] ~= 0 then
        return
    end
    if pose.position[2] < -9 then
        kagami.teleport(self, {position = checkpoints[state[3]], rotation = {0, 0, 0, 1}})
        state[1], state[7] = 0, 0
        state[5] += 1
        if state[4] == 3 then
            state[4] = 2
        end
        kagami.set(self, "ScriptState", {values = state})
        return
    end

    local grounded = false
    for _, contact in kagami.contacts(self) do
        if not contact.sensor and contact.phase ~= "Exit" and contact.normal[2] < -0.3 then
            grounded = true
            break
        end
    end

    local stage = state[4]
    if kagami.pressed(USE) and grounded then
        if stage == 0 and inReach(pose, 5.5, -33) then
            openGate("intake gate")
            state[3], state[4] = 2, 1
        elseif stage == 1 and state[2] == 1 and inReach(pose, 5.5, -64) then
            openGate("press gate")
            state[3], state[4] = 3, 2
        elseif stage == 4 and inReach(pose, 12.5, -122) then
            openGate("descent gate")
            state[3], state[4] = 6, 5
        end
    end

    if stage == 2 and grounded and inReach(pose, 5.5, -83) then
        state[3] = 4
        if state[2] == 0 and kagami.pressed(LAUNCH) then
            local angle = state[1]
            kagami.impulse(self, {-math.sin(angle) * 28, 32, -math.cos(angle) * 28})
            state[4], state[8] = 3, kagami.tick()
            kagami.set(self, "ScriptState", {values = state})
            return
        end
    elseif stage == 3 and grounded and kagami.tick() - state[8] > 12 then
        if z < -90 and z > -101 and pose.position[2] > 5 then
            state[3], state[4] = 5, 4
        elseif z > -85 then
            state[4] = 2
        end
    elseif stage == 5 and grounded and z < -152 and pose.position[2] > 2 then
        state[4], state[6] = 6, 1
        kagami.set(self, "ScriptState", {values = state})
        return
    end

    local camera = kagami.find("camera")
    if state[7] ~= 0 or kagami.pressed(FORM) then
        local target = if state[2] == 0 then "cube-form" else "roller-form"
        if state[7] ~= 0 then
            if kagami.copy_body_form(self, kagami.find(target)) then
                state[2] = 1 - state[2]
            end
            state[7] = 0
        elseif inReach(pose, 5.5, -64) or inReach(pose, 5.5, -83) then
            -- The press and pulse pad provide clearance even if a face is down.
            local heading = state[1]
            kagami.teleport(self, {
                position = {pose.position[1], 6.0, pose.position[3]},
                rotation = {0, math.sin(heading / 2), 0, math.cos(heading / 2)},
            })
            state[7] = 1
        elseif kagami.copy_body_form(self, kagami.find(target)) then
            state[2] = 1 - state[2]
        end
    elseif grounded then
        local yaw = -kagami.axis(YAW) * 1.55 * kagami.dt
        if yaw ~= 0 and kagami.turn_body(self, yaw) then
            state[1] = (state[1] + yaw) % (2 * math.pi)
        end
        local axis = kagami.axis(ROLL)
        if kagami.held(BRAKE) then
            local velocity = kagami.body_velocity(self)
            kagami.impulse(self, {-velocity.linear[1], 0, -velocity.linear[3]})
            kagami.angular_impulse(self, {
                -.10 * velocity.angular[1], -.10 * velocity.angular[2], -.10 * velocity.angular[3],
            })
        elseif axis ~= 0 then
            local x, zRoll = -math.cos(state[1]), math.sin(state[1])
            local angular = kagami.body_velocity(self).angular
            local along = x * angular[1] + zRoll * angular[3]
            local target = axis * (if state[2] == 0 then 9 else 7)
            local drive = (if state[2] == 0 then 24 else 60) * kagami.dt
            local gain = if state[2] == 0 then 0.06 else 0.16
            local impulse = math.clamp((target - along) * gain, -drive, drive)
            kagami.angular_impulse(self, {x * impulse, 0, zRoll * impulse})
        end
    end

    kagami.set(camera, "CameraRig", {yaw = state[1]})
    kagami.set(self, "ScriptState", {values = state})
end
