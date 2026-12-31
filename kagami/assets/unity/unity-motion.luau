-- SPDX-License-Identifier: Apache-2.0
local function rotation(point, q)
    local x, y, z, w = q[1],q[2],q[3],q[4]
    local a,b,c = point[1],point[2],point[3]
    local u,v,t = 2 * (y*c-z*b),2 * (z*a-x*c),2 * (x*b-y*a)
    return {a + w*u + y*t-z*v,b + w*v + z*u-x*t,c + w*t + x*v-y*u}
end

local function multiply(q, p)
    local x,y,z,w = q[1],q[2],q[3],q[4]
    local a,b,c,d = p[1],p[2],p[3],p[4]
    return {w*a + x*d + y*c-z*b,w*b-x*c + y*d + z*a,
            w*c + x*b-y*a + z*d,w*d-x*a-y*b-z*c}
end

function tick(self)
    local data = kagami.get(self, "ScriptState").values
    local index, shapes = data[2], data[3]
    if data[1] == 1 then
        local name = "Unity pendulum " .. index
        local anchor = kagami.get(kagami.find(name .. " home"), "Transform").position
        local phase = (kagami.tick() - 1) * kagami.dt * 2 * math.pi / data[4]
        local theta = -.5 * data[5] * math.cos(phase)
        local s = math.sin(theta)
        local q = {data[6]*s,data[7]*s,data[8]*s,math.cos(theta)}
        kagami.set(self, "Transform", {rotation = q})
        for i = 1, shapes do
            local id = kagami.find(name .. " body " .. i)
            local origin = kagami.get(kagami.find(name .. " body home " .. i), "Transform")
            local pos = origin.position
            local offset = rotation({pos[1]-anchor[1],pos[2]-anchor[2],pos[3]-anchor[3]},q)
            kagami.set(id,"Transform", {
                position = {anchor[1]+offset[1],anchor[2]+offset[2],anchor[3]+offset[3]},
                rotation = multiply(q,origin.rotation),
            })
        end
        return
    end

    if data[1] == 3 then
        local name = "Unity spikes " .. index
        local elapsed = (kagami.tick() - 1) * kagami.dt
        local extended = if elapsed % (data[4] + data[5]) >= data[4] then 1 else 0
        if data[6] ~= extended then
            local home = kagami.get(kagami.find(name .. " home"),"Transform").position
            kagami.set(self,"Transform",{position={home[1], if extended == 1 then home[2] else -200,home[3]}})
            for i = 1, shapes do
                local origin = kagami.get(kagami.find(name .. " body home " .. i),"Transform")
                local p = origin.position
                kagami.teleport(kagami.find(name .. " body " .. i), {
                    position={p[1], if extended == 1 then p[2] else -200,p[3]},
                    rotation=origin.rotation,
                })
            end
            data[6] = extended
            kagami.set(self,"ScriptState",{values=data})
        end
        return
    end

    local name = "Unity floor " .. index
    local timer = kagami.get(kagami.find(name .. " home"),"ScriptState").values
    local attempts = kagami.get(kagami.find("Unity attempts"),"ScriptState").values[1]
    local tick = kagami.tick()
    local recurring, restoreOnDeath = data[6] ~= 0, data[7] ~= 0
    local restore = (recurring or restoreOnDeath) and timer[6] ~= attempts
        or (recurring and timer[5] > 0 and tick >= timer[5])
    if restore then
        timer[4],timer[5],timer[6] = 0,0,attempts
    end
    local justDropped = timer[4] > 0 and tick >= timer[4] and timer[5] == 0
    if justDropped then
        timer[5] = tick + math.max(1, math.ceil(data[5] / kagami.dt))
    end
    if restore or justDropped then
        local height = if justDropped then -200 else timer[2]
        kagami.set(self,"Transform",{position={timer[1],height,timer[3]}})
        for i = 1, shapes do
            local origin = kagami.get(kagami.find(name .. " body home " .. i),"Transform")
            local p = origin.position
            kagami.teleport(kagami.find(name .. " body " .. i), {
                position = {p[1], if justDropped then -200 else p[2], p[3]},
                rotation = origin.rotation,
            })
        end
    elseif timer[4] == 0 then
        for i = 1, shapes do
            for _, contact in kagami.contacts(kagami.find(name .. " body " .. i)) do
                if contact.id == kagami.find("roller") and not contact.sensor
                    and contact.phase ~= "Exit" and contact.normal[2] > .3 then
                    timer[4] = tick + math.max(1, math.ceil(data[4] / kagami.dt))
                end
            end
        end
    end
    kagami.set(kagami.find(name .. " home"),"ScriptState",{values=timer})
end
