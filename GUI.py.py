import glfw
import imgui
from imgui.integrations.glfw import GlfwRenderer
import sys
import os
import ctypes
import time
import math
import random
import json
import threading
from OpenGL.GL import *

# WinAPI Constants & Types
PROCESS_ALL_ACCESS = 0x1F0FFF
TH32CS_SNAPPROCESS = 0x00000002
TH32CS_SNAPMODULE = 0x00000008
TH32CS_SNAPMODULE32 = 0x00000010

class PROCESSENTRY32(ctypes.Structure):
    _fields_ = [
        ("dwSize", ctypes.c_ulong),
        ("cntUsage", ctypes.c_ulong),
        ("th32ProcessID", ctypes.c_ulong),
        ("th32DefaultHeapID", ctypes.POINTER(ctypes.c_ulong)),
        ("th32ModuleID", ctypes.c_ulong),
        ("cntThreads", ctypes.c_ulong),
        ("th32ParentProcessID", ctypes.c_ulong),
        ("pcPriClassBase", ctypes.c_long),
        ("dwFlags", ctypes.c_ulong),
        ("szExeFile", ctypes.c_char * 260)
    ]

class MODULEENTRY32(ctypes.Structure):
    _fields_ = [
        ("dwSize", ctypes.c_ulong),
        ("th32ModuleID", ctypes.c_ulong),
        ("th32ProcessID", ctypes.c_ulong),
        ("GlblcntUsage", ctypes.c_ulong),
        ("ProccntUsage", ctypes.c_ulong),
        ("modBaseAddr", ctypes.POINTER(ctypes.c_byte)),
        ("modBaseSize", ctypes.c_ulong),
        ("hModule", ctypes.c_void_p),
        ("szModule", ctypes.c_char * 256),
        ("szExePath", ctypes.c_char * 260)
    ]

class Vector3(ctypes.Structure):
    _fields_ = [("x", ctypes.c_float), ("y", ctypes.c_float), ("z", ctypes.c_float)]

class Vector2(ctypes.Structure):
    _fields_ = [("x", ctypes.c_float), ("y", ctypes.c_float)]

# CS2 Offsets (Updated for current CS2 build)
class Offsets:
    dwLocalPlayerPawn = 0x1730118
    dwEntityList = 0x18C2D58
    dwViewMatrix = 0x19202E0
    dwViewAngles = 0x19309B0
    dwForceJump = 0x1729350
    
    m_iHealth = 0x334
    m_iTeamNum = 0x3CB
    m_vOldOrigin = 0x127C
    m_aimPunchAngle = 0x171C
    m_iIDEntIndex = 0x15A4
    m_hPlayerPawn = 0x7E4
    m_pEyeAngles = 0x1518
    m_fFlags = 0x3C8
    m_iDesiredFOV = 0x6CC
    m_pCameraServices = 0x1130
    m_sSanitizedPlayerName = 0x748
    m_pWeaponServices = 0x10A8
    m_hActiveWeapon = 0x58
    m_AttributeManager = 0x1098
    m_Item = 0x1F0
    m_iItemDefinitionIndex = 0x1BA
    
    # Skin Changer Offsets
    m_iItemIDLow = 0x2FA0
    m_iItemIDHigh = 0x2FA4
    m_nFallbackPaintKit = 0x31D8
    m_flFallbackWear = 0x31E0
    m_nFallbackStatTrak = 0x31D4
    m_nFallbackSeed = 0x31DC
    m_iEntityQuality = 0x2FA8
    m_szCustomName = 0x3148
    m_OriginalOwnerXuidLow = 0x31B4
    m_OriginalOwnerXuidHigh = 0x31B8

# WinAPI Constants
GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x80000
WS_EX_TRANSPARENT = 0x20
WS_EX_TOPMOST = 0x8
WS_EX_TOOLWINDOW = 0x80 # Hides from taskbar
LWA_ALPHA = 0x2
LWA_COLORKEY = 0x1
VK_INSERT = 0x2D # VK code for INSERT key

class CheatEngine:
    def __init__(self):
        self.pid = 0
        self.handle = None
        self.client_base = 0
        self.kernel32 = ctypes.windll.kernel32
        self.user32 = ctypes.windll.user32
        self.hdc = self.user32.GetDC(0)
        self.screen_w = self.user32.GetSystemMetrics(0)
        self.screen_h = self.user32.GetSystemMetrics(1)

    def attach(self):
        snapshot = self.kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
        entry = PROCESSENTRY32()
        entry.dwSize = ctypes.sizeof(PROCESSENTRY32)
        
        if self.kernel32.Process32First(snapshot, ctypes.byref(entry)):
            while True:
                if entry.szExeFile.decode() == "cs2.exe":
                    self.pid = entry.th32ProcessID
                    self.handle = self.kernel32.OpenProcess(PROCESS_ALL_ACCESS, False, self.pid)
                    break
                if not self.kernel32.Process32Next(snapshot, ctypes.byref(entry)):
                    break
        self.kernel32.CloseHandle(snapshot)
        
        if self.pid:
            self.client_base = self.get_module_base("client.dll")
            return True
        return False

    def get_module_base(self, module_name):
        snapshot = self.kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPMODULE | TH32CS_SNAPMODULE32, self.pid)
        entry = MODULEENTRY32()
        entry.dwSize = ctypes.sizeof(MODULEENTRY32)
        
        base = 0
        if self.kernel32.Module32First(snapshot, ctypes.byref(entry)):
            while True:
                if entry.szModule.decode().lower() == module_name.lower():
                    base = ctypes.cast(entry.modBaseAddr, ctypes.c_void_p).value
                    break
                if not self.kernel32.Module32Next(snapshot, ctypes.byref(entry)):
                    break
        self.kernel32.CloseHandle(snapshot)
        return base

    def read_mem(self, address, struct_type):
        buffer = struct_type()
        self.kernel32.ReadProcessMemory(self.handle, ctypes.c_void_p(address), ctypes.byref(buffer), ctypes.sizeof(struct_type), None)
        return buffer

    def read_string(self, address, size=64):
        buffer = ctypes.create_string_buffer(size)
        self.kernel32.ReadProcessMemory(self.handle, ctypes.c_void_p(address), buffer, size, None)
        try:
            return buffer.value.decode('utf-8')
        except:
            return "Unknown"

    def write_mem(self, address, value, struct_type):
        self.kernel32.WriteProcessMemory(self.handle, ctypes.c_void_p(address), ctypes.byref(value), ctypes.sizeof(struct_type), None)

    def world_to_screen(self, pos, matrix):
        w = matrix[12] * pos.x + matrix[13] * pos.y + matrix[14] * pos.z + matrix[15]
        if w < 0.01: return None
        
        x = matrix[0] * pos.x + matrix[1] * pos.y + matrix[2] * pos.z + matrix[3]
        y = matrix[4] * pos.x + matrix[5] * pos.y + matrix[6] * pos.z + matrix[7]
        
        inv_w = 1.0 / w
        x *= inv_w
        y *= inv_w
        
        screen_x = (self.screen_w / 2) * (1.0 + x)
        screen_y = (self.screen_h / 2) * (1.0 - y)
        return screen_x, screen_y

    def calculate_angles(self, local_pos, target_pos):
        delta = Vector3(target_pos.x - local_pos.x, target_pos.y - local_pos.y, target_pos.z - local_pos.z)
        dist = math.sqrt(delta.x**2 + delta.y**2 + delta.z**2)
        
        yaw = math.atan2(delta.y, delta.x) * 180 / math.pi
        pitch = -math.asin(delta.z / dist) * 180 / math.pi
        
        return Vector2(pitch, yaw)

    def get_fov(self, view_angles, target_angles):
        delta_pitch = target_angles.x - view_angles.x
        delta_yaw = target_angles.y - view_angles.y
        
        # Normalize yaw
        if delta_yaw > 180: delta_yaw -= 360
        if delta_yaw < -180: delta_yaw += 360
        
        return math.sqrt(delta_pitch**2 + delta_yaw**2)

class SkinManager:
    def __init__(self):
        self.skin_database = {
            # Pistols
            "weapon_deagle": {
                "name": "Desert Eagle",
                "skins": {
                    37: "Blaze",
                    527: "Fennec Fox",
                    645: "Printstream",
                    231: "Pilot",
                    397: "Directive",
                    425: "Kumicho Dragon",
                    469: "Golden Koi"
                }
            },
            "weapon_elite": {
                "name": "Dual Berettas",
                "skins": {
                    28: "Demolition",
                    447: "Dualing Dragons",
                    544: "Melondrama",
                    298: "Marina",
                    249: "Black Limba"
                }
            },
            "weapon_fiveseven": {
                "name": "Five-SeveN",
                "skins": {
                    660: "Angry Mob",
                    610: "Fowl Play",
                    387: "Monkey Business",
                    353: "Fuchsia Is Now",
                    44: "Case Hardened"
                }
            },
            "weapon_glock": {
                "name": "Glock-18",
                "skins": {
                    353: "Fade",
                    38: "Dragon Tattoo",
                    219: "Steel Disruption",
                    437: "Wasteland Rebel",
                    586: "Snack Attack",
                    623: "Gamma Doppler"
                }
            },
            "weapon_p250": {
                "name": "P250",
                "skins": {
                    404: "See Ya Later",
                    551: "Nevermore",
                    102: "Mehndi",
                    294: "Splash"
                }
            },
            "weapon_tec9": {
                "name": "Tec-9",
                "skins": {
                    614: "Decimator",
                    459: "Fuel Injector",
                    555: "Ice Cap"
                }
            },
            "weapon_usp_silencer": {
                "name": "USP-S",
                "skins": {
                    504: "Cortex",
                    637: "Neo-Noir",
                    183: "Dark Water",
                    60: "Guardian",
                    313: "Orion"
                }
            },
            # Rifles
            "weapon_ak47": {
                "name": "AK-47",
                "skins": {
                    180: "Case Hardened",
                    524: "Bloodsport", 
                    639: "Neon Rider",
                    302: "Vulcan",
                    282: "Redline",
                    675: "Ice Coaled",
                    344: "Steel Delta",
                    380: "Elite Build",
                    675: "Ice Coaled",
                    675: "Ice Coaled"
                }
            },
            "weapon_m4a1": {
                "name": "M4A4",
                "skins": {
                    309: "Howl",
                    255: "Dragon King", 
                    336: "Poseidon",
                    400: "Asiimov",
                    449: "Buzz Kill",
                    512: "Neo-Noir",
                    588: "In Living Color",
                    632: "The Emperor",
                    255: "Dragon King",
                    255: "Dragon King"
                }
            },
            "weapon_m4a1_silencer": {
                "name": "M4A1-S",
                "skins": {
                    644: "Printstream",
                    301: "Hyper Beast",
                    644: "Printstream",
                    644: "Printstream",
                    644: "Printstream",
                    644: "Printstream",
                    644: "Printstream",
                    644: "Printstream"
                }
            },
            "weapon_awp": {
                "name": "AWP",
                "skins": {
                    344: "Dragon Lore",
                    344: "Dragon Lore",
                    344: "Dragon Lore",
                    344: "Dragon Lore",
                    344: "Dragon Lore",
                    344: "Dragon Lore",
                    344: "Dragon Lore",
                    344: "Dragon Lore"
                }
            },
            # Heavy
            "weapon_nova": {
                "name": "Nova",
                "skins": {
                    537: "Hyper Beast",
                    537: "Hyper Beast",
                    537: "Hyper Beast",
                    537: "Hyper Beast",
                    537: "Hyper Beast",
                    537: "Hyper Beast",
                    537: "Hyper Beast",
                    537: "Hyper Beast"
                }
            },
            "weapon_m249": {
                "name": "M249",
                "skins": {
                    547: "Nebula Crusader",
                    547: "Nebula Crusader",
                    547: "Nebula Crusader",
                    547: "Nebula Crusader",
                    547: "Nebula Crusader",
                    547: "Nebula Crusader",
                    547: "Nebula Crusader",
                    547: "Nebula Crusader"
                }
            },
            # Knives
            "weapon_knife": {
                "name": "Default Knife",
                "skins": {
                    0: "Default",
                    5: "Fade",
                    12: "Crimson Web",
                    38: "Case Hardened",
                    59: "Slaughter",
                    42: "Safari Mesh",
                    40: "Scorched",
                    42: "Safari Mesh",
                    43: "Boreal Forest",
                    44: "Urban Masked",
                    45: "Night Stripe",
                    5: "Fade",
                    12: "Crimson Web",
                    38: "Case Hardened",
                    59: "Slaughter"
                }
            },
            "weapon_knife_m9_bayonet": {
                "name": "M9 Bayonet",
                "skins": {
                    0: "Default",
                    5: "Fade",
                    12: "Crimson Web",
                    38: "Case Hardened",
                    59: "Slaughter",
                    42: "Safari Mesh",
                    40: "Scorched",
                    43: "Boreal Forest",
                    44: "Urban Masked",
                    45: "Night Stripe"
                }
            },
            "weapon_bayonet": {
                "name": "Bayonet",
                "skins": {
                    0: "Default",
                    5: "Fade",
                    12: "Crimson Web",
                    38: "Case Hardened",
                    59: "Slaughter",
                    42: "Safari Mesh",
                    40: "Scorched",
                    43: "Boreal Forest",
                    44: "Urban Masked",
                    45: "Night Stripe"
                }
            },
            "weapon_knife_karambit": {
                "name": "Karambit",
                "skins": {
                    0: "Default",
                    5: "Fade",
                    12: "Crimson Web",
                    38: "Case Hardened",
                    59: "Slaughter",
                    42: "Safari Mesh",
                    40: "Scorched",
                    43: "Boreal Forest",
                    44: "Urban Masked",
                    45: "Night Stripe"
                }
            },
            "weapon_knife_butterfly": {
                "name": "Butterfly Knife",
                "skins": {
                    0: "Default",
                    5: "Fade",
                    12: "Crimson Web",
                    38: "Case Hardened",
                    59: "Slaughter",
                    42: "Safari Mesh",
                    40: "Scorched",
                    43: "Boreal Forest",
                    44: "Urban Masked",
                    45: "Night Stripe"
                }
            }
        }
        
        self.weapon_mapping = {
            # Pistols
            1: "weapon_deagle",
            2: "weapon_elite", 
            3: "weapon_fiveseven",
            4: "weapon_glock",
            36: "weapon_p250",
            30: "weapon_tec9",
            61: "weapon_usp_silencer",
            32: "weapon_p2000",
            63: "weapon_cz75a",
            64: "weapon_revolver",
            
            # Rifles
            7: "weapon_ak47",
            60: "weapon_m4a1_silencer",
            16: "weapon_m4a1",
            8: "weapon_aug",
            39: "weapon_sg556",
            10: "weapon_famas",
            13: "weapon_galilar",
            
            # Sniper
            9: "weapon_awp",
            38: "weapon_scar20",
            40: "weapon_ssg08",
            11: "weapon_g3sg1",
            
            # SMG
            17: "weapon_mac10",
            33: "weapon_mp7",
            24: "weapon_ump45",
            19: "weapon_p90",
            26: "weapon_bizon",
            34: "weapon_mp9",
            23: "weapon_mp5sd",
            
            # Heavy
            25: "weapon_m249",
            14: "weapon_nova",
            28: "weapon_sawedoff",
            29: "weapon_negev",
            35: "weapon_mag7",
            27: "weapon_xm1014",
            
            # Knives
            42: "weapon_knife",
            59: "weapon_knife_m9_bayonet",
            500: "weapon_bayonet",
            503: "weapon_knife_karambit",
            505: "weapon_knife_butterfly",
            506: "weapon_knife_falchion",
            507: "weapon_knife_flip",
            508: "weapon_knife_gut",
            509: "weapon_knife_tactical",
            512: "weapon_knife_survival_bowie",
            514: "weapon_knife_ursus",
            515: "weapon_knife_gypsy_jackknife",
            516: "weapon_knife_stiletto",
            519: "weapon_knife_widowmaker",
            520: "weapon_knife_css",
            522: "weapon_knife_cord",
            523: "weapon_knife_canis",
            524: "weapon_knife_outdoor",
            525: "weapon_knife_skeleton",
            526: "weapon_knife_ghost"
        }
        
        self.knife_types = {
            0: "Default",
            1: "M9 Bayonet",
            2: "Bayonet", 
            3: "Karambit",
            4: "Butterfly Knife",
            5: "Falchion Knife",
            6: "Flip Knife",
            7: "Gut Knife",
            8: "Huntsman Knife",
            9: "Bowie Knife",
            10: "Ursus Knife",
            11: "Navaja Knife",
            12: "Stiletto Knife",
            13: "Talwar Knife",
            14: "CSS Knife",
            15: "Paracord Knife",
            16: "Survival Knife",
            17: "Nomad Knife",
            18: "Skeleton Knife",
            19: "Ghost Knife"
        }
        
        self.glove_types = {
            0: "Default",
            1: "Bloodhound Gloves",
            2: "Sport Gloves", 
            3: "Driver Gloves",
            4: "Hand Wraps",
            5: "Moto Gloves",
            6: "Specialist Gloves",
            7: "Hydra Gloves",
            8: "Broken Fang Gloves"
        }
        
        self.current_skins = {}  # weapon_name -> skin_data
        self.skin_config_enabled = False
        self.last_skin_apply_time = 0.0
        
    def get_weapon_name(self, item_definition_index):
        """Get weapon name from item definition index"""
        return self.weapon_mapping.get(item_definition_index, "weapon_unknown")
        
    def get_weapon_info(self, weapon_name):
        """Get weapon info from database"""
        return self.skin_database.get(weapon_name, {"name": "Unknown", "skins": {0: "Default"}})
        
    def get_skin_name(self, weapon_name, paint_kit):
        """Get skin name for weapon and paint kit"""
        weapon_info = self.get_weapon_info(weapon_name)
        return weapon_info["skins"].get(paint_kit, f"Skin #{paint_kit}")
        
    def set_skin(self, weapon_name, paint_kit, wear=0.001, seed=0, stattrak=0, quality=0):
        """Set skin configuration for weapon"""
        self.current_skins[weapon_name] = {
            "paint_kit": paint_kit,
            "wear": wear,
            "seed": seed,
            "stattrak": stattrak,
            "quality": quality,
            "custom_name": ""
        }
        
    def get_skin_config(self, weapon_name):
        """Get skin configuration for weapon"""
        return self.current_skins.get(weapon_name, {
            "paint_kit": 0,
            "wear": 0.001,
            "seed": 0,
            "stattrak": 0,
            "quality": 0,
            "custom_name": ""
        })
        
    def apply_skins_to_weapon(self, engine, weapon_ptr):
        """Apply skin configuration to weapon in memory with error handling"""
        try:
            if not self.skin_config_enabled or not weapon_ptr or weapon_ptr == 0:
                return False
                
            # Validate weapon pointer
            if not isinstance(weapon_ptr, int) or weapon_ptr < 0x1000:
                return False
                
            # Read current weapon info with validation
            try:
                item_definition_index = engine.read_mem(weapon_ptr + Offsets.m_iItemDefinitionIndex, ctypes.c_uint16).value
                if not isinstance(item_definition_index, int) or item_definition_index < 0:
                    return False
            except:
                return False
                
            weapon_name = self.get_weapon_name(item_definition_index)
            if weapon_name == "weapon_unknown" or weapon_name not in self.current_skins:
                return False
                
            skin_config = self.current_skins[weapon_name]
            
            # Validate skin config values
            if not isinstance(skin_config["paint_kit"], int) or skin_config["paint_kit"] < 0:
                return False
            if not isinstance(skin_config["wear"], (int, float)) or skin_config["wear"] < 0 or skin_config["wear"] > 1:
                return False
            if not isinstance(skin_config["seed"], int) or skin_config["seed"] < 0:
                return False
            if not isinstance(skin_config["stattrak"], int) or skin_config["stattrak"] < 0:
                return False
            if not isinstance(skin_config["quality"], int) or skin_config["quality"] < 0:
                return False
            
            # Apply skin attributes with error checking
            try:
                engine.write_mem(weapon_ptr + Offsets.m_nFallbackPaintKit, 
                               ctypes.c_int(skin_config["paint_kit"]), ctypes.c_int)
                engine.write_mem(weapon_ptr + Offsets.m_flFallbackWear, 
                               ctypes.c_float(skin_config["wear"]), ctypes.c_float)
                engine.write_mem(weapon_ptr + Offsets.m_nFallbackSeed, 
                               ctypes.c_int(skin_config["seed"]), ctypes.c_int)
                engine.write_mem(weapon_ptr + Offsets.m_nFallbackStatTrak, 
                               ctypes.c_int(skin_config["stattrak"]), ctypes.c_int)
                engine.write_mem(weapon_ptr + Offsets.m_iEntityQuality, 
                               ctypes.c_int(skin_config["quality"]), ctypes.c_int)
                               
                # Set item IDs to make it "owned"
                engine.write_mem(weapon_ptr + Offsets.m_iItemIDLow, 
                               ctypes.c_uint32(0xFFFFFFFF), ctypes.c_uint32)
                engine.write_mem(weapon_ptr + Offsets.m_iItemIDHigh, 
                               ctypes.c_uint32(0xFFFFFFFF), ctypes.c_uint32)
                               
                return True
                
            except Exception as e:
                print(f"Error writing skin data to memory: {e}")
                return False
                
        except Exception as e:
            print(f"Error in apply_skins_to_weapon: {e}")
            return False
            
    def apply_skins_to_local_player(self, engine, local_pawn):
        """Apply skins to all weapons of local player with improved error handling"""
        try:
            if not self.skin_config_enabled or not local_pawn or local_pawn == 0:
                return False
                
            # Validate local pawn pointer
            if not isinstance(local_pawn, int) or local_pawn < 0x1000:
                return False
                
            # Get weapon services
            try:
                weapon_services = engine.read_mem(local_pawn + Offsets.m_pWeaponServices, ctypes.c_void_p).value
                if not weapon_services or weapon_services == 0:
                    return False
            except:
                return False
                
            # Get active weapon handle
            try:
                active_weapon_handle = engine.read_mem(weapon_services + Offsets.m_hActiveWeapon, ctypes.c_uint32).value
                if active_weapon_handle == 0xFFFFFFFF or active_weapon_handle == 0:
                    return False
            except:
                return False
                
            # Get entity list
            try:
                ent_list = engine.read_mem(engine.client_base + Offsets.dwEntityList, ctypes.c_void_p).value
                if not ent_list or ent_list == 0:
                    return False
            except:
                return False
                
            # Get active weapon entity
            try:
                list_entry = engine.read_mem(ent_list + 0x8 * ((active_weapon_handle & 0x7FFF) >> 9) + 16, ctypes.c_void_p).value
                if not list_entry or list_entry == 0:
                    return False
            except:
                return False
                
            weapon_ptr = engine.read_mem(list_entry + 120 * (active_weapon_handle & 0x1FF), ctypes.c_void_p).value
            if not weapon_ptr or weapon_ptr == 0:
                return False
                
            # Apply skin to active weapon
            return self.apply_skins_to_weapon(engine, weapon_ptr)
            
        except Exception as e:
            print(f"Error applying skins to local player: {e}")
            return False
            
    def load_config(self, config_data):
        """Load skin configuration from data"""
        if "skins" in config_data:
            self.current_skins = config_data["skins"]
        if "skin_config_enabled" in config_data:
            self.skin_config_enabled = config_data["skin_config_enabled"]
            
    def save_config(self):
        """Save skin configuration to data"""
        return {
            "skins": self.current_skins,
            "skin_config_enabled": self.skin_config_enabled
        }

skin_manager = SkinManager()
engine = CheatEngine()
_gamma_ramp_default = None
_gamma_last_value = None

def _build_gamma_ramp(scale):
    ramp = (ctypes.c_ushort * (3 * 256))()
    for i in range(256):
        value = int(min(65535, max(0, i * 256 * scale)))
        ramp[i] = value
        ramp[i + 256] = value
        ramp[i + 512] = value
    return ramp

def apply_world_effects():
    global _gamma_ramp_default, _gamma_last_value
    try:
        gdi32 = ctypes.windll.gdi32
        if _gamma_ramp_default is None:
            _gamma_ramp_default = (ctypes.c_ushort * (3 * 256))()
            gdi32.GetDeviceGammaRamp(engine.hdc, ctypes.byref(_gamma_ramp_default))
        target_scale = 1.0 - (Config.world_nightmode * 0.55)
        if not Config.master_switch:
            target_scale = 1.0
        if _gamma_last_value is None or abs(_gamma_last_value - target_scale) > 0.02:
            ramp = _build_gamma_ramp(target_scale)
            gdi32.SetDeviceGammaRamp(engine.hdc, ctypes.byref(ramp))
            _gamma_last_value = target_scale
    except:
        pass

def cheat_loop():
    global engine
    old_punch = Vector2(0, 0)
    
    while True:
        apply_config_contracts()
        apply_world_effects()
        if not Config.master_switch:
            if Config.skin_apply_requested:
                Config.skin_changer_status = "Master OFF"
            time.sleep(0.5)
            continue
            
        if not engine.handle:
            if not engine.attach():
                Config.engine_status = "Waiting for CS2..."
                time.sleep(2)
                continue
            Config.engine_status = "Connected (Python Native)"

        try:
            # --- Local Player Data ---
            local_pawn = engine.read_mem(engine.client_base + Offsets.dwLocalPlayerPawn, ctypes.c_void_p).value
            if not local_pawn:
                if Config.skin_apply_requested:
                    Config.skin_changer_status = "Waiting for player"
                    if time.time() - Config.skin_apply_request_time > 3.0:
                        Config.skin_apply_requested = False
                        Config.skin_changer_status = "Apply timeout"
                continue
            
            local_team = engine.read_mem(local_pawn + Offsets.m_iTeamNum, ctypes.c_int).value
            local_health = engine.read_mem(local_pawn + Offsets.m_iHealth, ctypes.c_int).value
            if local_health <= 0:
                if Config.skin_apply_requested:
                    Config.skin_changer_status = "Player dead"
                    if time.time() - Config.skin_apply_request_time > 3.0:
                        Config.skin_apply_requested = False
                        Config.skin_changer_status = "Apply timeout"
                continue

            # --- FOV Changer ---
            try:
                camera_services = engine.read_mem(local_pawn + Offsets.m_pCameraServices, ctypes.c_void_p).value
                if camera_services:
                    current_fov = engine.read_mem(camera_services + Offsets.m_iDesiredFOV, ctypes.c_uint32).value
                    target_fov = int(Config.misc_fov)
                    if current_fov != target_fov:
                        engine.write_mem(camera_services + Offsets.m_iDesiredFOV, ctypes.c_uint32(target_fov), ctypes.c_uint32)
            except: pass

            # --- Skin Changer ---
            try:
                force_apply = Config.skin_apply_requested
                if force_apply and not skin_manager.skin_config_enabled:
                    Config.skin_apply_requested = False
                    Config.skin_changer_status = "Skin changer disabled"
                elif skin_manager.skin_config_enabled:
                    current_time = time.time()
                    should_apply = force_apply or (current_time - skin_manager.last_skin_apply_time > 0.5)
                    if should_apply:
                        success = skin_manager.apply_skins_to_local_player(engine, local_pawn)
                        if success:
                            Config.skin_changer_status = "Applied"
                            if Config.skin_knife_type > 0:
                                Config.skin_changer_status = "Applied+Knife"
                        else:
                            Config.skin_changer_status = "Failed"
                        skin_manager.last_skin_apply_time = current_time
                        if force_apply:
                            Config.skin_apply_requested = False
            except Exception as e:
                Config.skin_apply_requested = False
                Config.skin_changer_status = f"Error: {str(e)[:20]}"

            # --- BunnyHop ---
            if Config.misc_bhop:
                if engine.user32.GetAsyncKeyState(0x20) & 0x8000: # SPACE
                    f_flags = engine.read_mem(local_pawn + Offsets.m_fFlags, ctypes.c_int).value
                    if f_flags & (1 << 0): # On ground
                        engine.write_mem(engine.client_base + Offsets.dwForceJump, ctypes.c_int(65537), ctypes.c_int)
                    else:
                        engine.write_mem(engine.client_base + Offsets.dwForceJump, ctypes.c_int(256), ctypes.c_int)

            # --- Visuals & LegitBot Prep ---
            view_matrix = (ctypes.c_float * 16)()
            engine.kernel32.ReadProcessMemory(engine.handle, ctypes.c_void_p(engine.client_base + Offsets.dwViewMatrix), ctypes.byref(view_matrix), 64, None)
            
            ent_list = engine.read_mem(engine.client_base + Offsets.dwEntityList, ctypes.c_void_p).value
            if not ent_list: continue

            best_target_angles = None
            min_fov = Config.legit_fov
            current_view_angles = engine.read_mem(engine.client_base + Offsets.dwViewAngles, Vector2)

            # --- Entity Loop ---
            for i in range(1, 64):
                list_entry = engine.read_mem(ent_list + 0x8 * ((i & 0x7FFF) >> 9) + 16, ctypes.c_void_p).value
                if not list_entry: continue
                controller = engine.read_mem(list_entry + 120 * (i & 0x1FF), ctypes.c_void_p).value
                if not controller: continue
                
                # 2. Get Pawn via Handle
                pawn_handle = engine.read_mem(controller + Offsets.m_hPlayerPawn, ctypes.c_uint32).value
                if not pawn_handle: continue
                
                list_entry_pawn = engine.read_mem(ent_list + 0x8 * ((pawn_handle & 0x7FFF) >> 9) + 16, ctypes.c_void_p).value
                if not list_entry_pawn: continue
                pawn_ptr = engine.read_mem(list_entry_pawn + 120 * (pawn_handle & 0x1FF), ctypes.c_void_p).value
                
                if not pawn_ptr or pawn_ptr == local_pawn: continue

                # 3. Check Team & Health
                pawn_team = engine.read_mem(pawn_ptr + Offsets.m_iTeamNum, ctypes.c_int).value
                pawn_health = engine.read_mem(pawn_ptr + Offsets.m_iHealth, ctypes.c_int).value
                if pawn_health <= 0 or pawn_health > 100: continue
                
                is_enemy = (pawn_team != local_team)
                if Config.player_enemy_only and not is_enemy: continue
                if not Config.player_show_team and not is_enemy: continue

                # 4. Positions & W2S
                origin = engine.read_mem(pawn_ptr + Offsets.m_vOldOrigin, Vector3)
                head_pos = Vector3(origin.x, origin.y, origin.z + 72.0)
                
                screen_origin = engine.world_to_screen(origin, view_matrix)
                screen_head = engine.world_to_screen(head_pos, view_matrix)

                # --- Visuals (ESP) ---
                if Config.esp_enabled and screen_origin and screen_head:
                    h = int(screen_origin[1] - screen_head[1])
                    w = h // 2
                    if h <= 0 or w <= 0:
                        continue
                    x = int(screen_head[0] - w // 2)
                    y = int(screen_head[1])
                    Config.visuals_running = True
                    
                    color = 0x0000FF if is_enemy else 0x00FF00 # BGR (Red for enemy, Green for team)
                    
                    # Drawing via GDI
                    if Config.esp_box:
                        pen = ctypes.windll.gdi32.CreatePen(0, 2, color)
                        old_pen = ctypes.windll.gdi32.SelectObject(engine.hdc, pen)
                        ctypes.windll.gdi32.MoveToEx(engine.hdc, x, y, None)
                        ctypes.windll.gdi32.LineTo(engine.hdc, x + w, y)
                        ctypes.windll.gdi32.LineTo(engine.hdc, x + w, y + h)
                        ctypes.windll.gdi32.LineTo(engine.hdc, x, y + h)
                        ctypes.windll.gdi32.LineTo(engine.hdc, x, y)
                        ctypes.windll.gdi32.SelectObject(engine.hdc, old_pen)
                        ctypes.windll.gdi32.DeleteObject(pen)

                    if Config.esp_health:
                        health_h = int(h * (pawn_health / 100.0))
                        health_color = 0x00FF00 if pawn_health > 50 else 0x00FFFF if pawn_health > 25 else 0x0000FF
                        pen = ctypes.windll.gdi32.CreatePen(0, 3, health_color)
                        old_pen = ctypes.windll.gdi32.SelectObject(engine.hdc, pen)
                        ctypes.windll.gdi32.MoveToEx(engine.hdc, x - 6, y + h, None)
                        ctypes.windll.gdi32.LineTo(engine.hdc, x - 6, y + h - health_h)
                        ctypes.windll.gdi32.SelectObject(engine.hdc, old_pen)
                        ctypes.windll.gdi32.DeleteObject(pen)

                    if Config.esp_name:
                        name = engine.read_string(controller + Offsets.m_sSanitizedPlayerName)
                        # Minimal drawing via GDI (TextOut)
                        ctypes.windll.gdi32.SetTextColor(engine.hdc, 0xFFFFFF)
                        ctypes.windll.gdi32.SetBkMode(engine.hdc, 1)
                        ctypes.windll.gdi32.TextOutA(engine.hdc, x, y - 15, name.encode('ascii', 'ignore'), len(name))

                    if Config.esp_distance:
                        local_origin = engine.read_mem(local_pawn + Offsets.m_vOldOrigin, Vector3)
                        dist = math.sqrt((origin.x - local_origin.x)**2 + (origin.y - local_origin.y)**2 + (origin.z - local_origin.z)**2) / 39.37 # inches to meters
                        dist_str = f"{int(dist)}m"
                        ctypes.windll.gdi32.TextOutA(engine.hdc, x + w + 5, y, dist_str.encode('ascii'), len(dist_str))

                    if Config.esp_weapon:
                        # Simple weapon reading (just item ID for now)
                        weapon_services = engine.read_mem(pawn_ptr + Offsets.m_pWeaponServices, ctypes.c_void_p).value
                        if weapon_services:
                            active_weapon_handle = engine.read_mem(weapon_services + Offsets.m_hActiveWeapon, ctypes.c_uint32).value
                            if active_weapon_handle != 0xFFFFFFFF:
                                weapon_ent_entry = engine.read_mem(ent_list + 0x8 * ((active_weapon_handle & 0x7FFF) >> 9) + 16, ctypes.c_void_p).value
                                if weapon_ent_entry:
                                    weapon_ptr = engine.read_mem(weapon_ent_entry + 120 * (active_weapon_handle & 0x1FF), ctypes.c_void_p).value
                                    if weapon_ptr:
                                        item_id = engine.read_mem(weapon_ptr + Offsets.m_AttributeManager + Offsets.m_Item + Offsets.m_iItemDefinitionIndex, ctypes.c_uint16).value
                                        weapon_str = f"ID: {item_id}" # Mapping IDs to names would be better but this is stable
                                        ctypes.windll.gdi32.TextOutA(engine.hdc, x, y + h + 5, weapon_str.encode('ascii'), len(weapon_str))

                # --- LegitBot (Target Selection) ---
                if Config.legit_enabled and is_enemy:
                    local_origin = engine.read_mem(local_pawn + Offsets.m_vOldOrigin, Vector3)
                    local_head = Vector3(local_origin.x, local_origin.y, local_origin.z + 68.0)
                    
                    target_angles = engine.calculate_angles(local_head, head_pos)
                    fov = engine.get_fov(current_view_angles, target_angles)
                    
                    if fov < min_fov:
                        min_fov = fov
                        best_target_angles = target_angles

            if Config.legit_enabled:
                aim_punch = engine.read_mem(local_pawn + Offsets.m_aimPunchAngle, Vector2)
                is_shooting = (engine.user32.GetAsyncKeyState(0x01) & 0x8000) != 0
                is_aiming = False
                if Config.legit_aim_key == 0:
                    is_aiming = is_shooting
                elif Config.legit_aim_key == 1:
                    is_aiming = (engine.user32.GetAsyncKeyState(0x02) & 0x8000) != 0
                elif Config.legit_aim_key == 2:
                    is_aiming = (engine.user32.GetAsyncKeyState(0x12) & 0x8000) != 0
                else:
                    is_aiming = is_shooting
                
                if is_shooting:
                    current_view_angles.x += (old_punch.x - aim_punch.x * 2.0) * Config.legit_recoil_x
                    current_view_angles.y += (old_punch.y - aim_punch.y * 2.0) * Config.legit_recoil_y
                    engine.write_mem(engine.client_base + Offsets.dwViewAngles, current_view_angles, Vector2)
                old_punch = aim_punch

                if best_target_angles and is_aiming:
                    current_view_angles.x += (best_target_angles.x - current_view_angles.x) / Config.legit_smooth
                    current_view_angles.y += (best_target_angles.y - current_view_angles.y) / Config.legit_smooth
                    engine.write_mem(engine.client_base + Offsets.dwViewAngles, current_view_angles, Vector2)
                Config.legitbot_running = is_aiming or is_shooting

            if Config.legit_autofire:
                cross_id = engine.read_mem(local_pawn + Offsets.m_iIDEntIndex, ctypes.c_int).value
                if cross_id > 0 and cross_id != 0xFFFFFFFF:
                    ent_list_ptr = engine.read_mem(engine.client_base + Offsets.dwEntityList, ctypes.c_void_p).value
                    if ent_list_ptr:
                        idx = (cross_id & 0x7FFF)
                        list_entry = engine.read_mem(ent_list_ptr + 0x8 * (idx >> 9) + 0x10, ctypes.c_void_p).value
                        if list_entry:
                            target_pawn = engine.read_mem(list_entry + 120 * (idx & 0x1FF), ctypes.c_void_p).value
                            if target_pawn:
                                target_team = engine.read_mem(target_pawn + Offsets.m_iTeamNum, ctypes.c_int).value
                                target_hp = engine.read_mem(target_pawn + Offsets.m_iHealth, ctypes.c_int).value
                                if target_team != local_team and target_hp > 0:
                                    now = time.time()
                                    min_delay = max(0.0, Config.legit_trigger_delay_ms / 1000.0)
                                    if now - Config.legit_last_trigger_time >= min_delay:
                                        engine.user32.mouse_event(0x0002, 0, 0, 0, 0)
                                        time.sleep(0.008)
                                        engine.user32.mouse_event(0x0004, 0, 0, 0, 0)
                                        Config.legit_last_trigger_time = now

        except Exception as e:
            Config.visuals_running = False
            Config.legitbot_running = False
            set_runtime_error(f"Loop error: {str(e)[:80]}")
        time.sleep(0.001)

class Config:
    # --- State ---
    master_switch = True
    active_tab = 0
    active_subtab = 0
    menu_width = 950
    menu_height = 650
    
    # --- Animation State ---
    tab_alpha = 1.0
    target_tab = 0
    animating = False
    last_frame_time = time.time()
    
    # --- Background Effects ---
    bg_particles = [] # (x, y, dx, dy)
    for _ in range(50):
        bg_particles.append({
            'x': random.uniform(0, 950),
            'y': random.uniform(0, 650),
            'dx': random.uniform(-0.5, 0.5),
            'dy': random.uniform(-0.5, 0.5)
        })
    
    # --- Legitbot ---
    legit_enabled = True
    legit_fov = 1.85
    legit_smooth = 4.2
    legit_recoil_x = 0.45
    legit_recoil_y = 0.55
    legit_priority = 0
    legit_autofire = False
    legit_hitchance = 55
    legit_aim_key = 0
    legit_trigger_delay_ms = 40
    legit_last_trigger_time = 0.0
    
    # --- Visuals ---
    esp_enabled = True
    esp_box = True
    esp_box_type = 1
    esp_name = True
    esp_health = True
    esp_weapon = True
    esp_skeleton = False
    esp_distance = True
    esp_chams = False
    esp_glow = False
    esp_nightmode = 0.0
    
    # --- Players ---
    player_enemy_only = True
    player_show_team = False
    
    # --- Status ---
    engine_status = "Waiting for CS2..."
    visuals_running = False
    legitbot_running = False
    player_show_local = False
    player_dormant = False
    player_offscreen = False
    player_health_type = 0 # 0: Bar, 1: Text, 2: Both
    player_box_color = (1.0, 1.0, 1.0, 1.0)
    skin_changer_status = "Idle" # Status for skin changer
    skin_apply_requested = False
    skin_apply_request_time = 0.0
    
    # --- World ---
    world_nightmode = 0.0
    world_skybox = 0 # 0: Default, 1: Night, 2: Clear, 3: Sunset
    world_fog = False
    world_fog_density = 0.5
    world_no_smoke = False
    world_no_flash = False
    
    # --- Misc ---
    misc_bhop = True
    misc_autostrafe = False
    misc_fov = 95.0
    misc_viewmodel_fov = 68.0
    misc_thirdperson = False
    misc_spectators = True
    misc_watermark = True
    misc_hitsound = 0 # 0: None, 1: Metallic, 2: Bell
    
    # --- Skins ---
    skin_enabled = False
    skin_knife_type = 0
    skin_gloves_type = 0
    skin_wear = 0.001
    skin_weapon_category = 0
    skin_selected_weapon = 0
    
    # --- Config ---
    config_name = "default"
    save_notification_time = 0
    contract_status = "OK"
    runtime_error = ""
    runtime_error_time = 0.0

def apply_config_contracts():
    notices = []
    if Config.esp_box_type != 0:
        Config.esp_box_type = 0
        notices.append("Box Rendering: only Full Square is available")
    if Config.esp_skeleton:
        Config.esp_skeleton = False
        notices.append("Player Bone Skeleton is unavailable")
    if Config.esp_chams:
        Config.esp_chams = False
        notices.append("Wallhack Chams is unavailable")
    if Config.esp_glow:
        Config.esp_glow = False
        notices.append("Silhouette Glow FX is unavailable")
    if Config.esp_nightmode > 0:
        Config.esp_nightmode = 0.0
        notices.append("Environment Darkening moved to World tab")
    if Config.player_show_local:
        Config.player_show_local = False
        notices.append("Show Local Player is unavailable")
    if Config.player_dormant:
        Config.player_dormant = False
        notices.append("Show Dormant Players is unavailable")
    if Config.player_offscreen:
        Config.player_offscreen = False
        notices.append("Offscreen Indicators are unavailable")
    if Config.world_skybox != 0:
        Config.world_skybox = 0
        notices.append("Skybox Override is unavailable")
    if Config.world_fog:
        Config.world_fog = False
        notices.append("Atmosphere Fog is unavailable")
    if Config.world_no_smoke:
        Config.world_no_smoke = False
        notices.append("No Volumetric Smoke is unavailable")
    if Config.world_no_flash:
        Config.world_no_flash = False
        notices.append("No Flashbang Blindness is unavailable")
    if Config.misc_autostrafe:
        Config.misc_autostrafe = False
        notices.append("Directional Auto Strafer is unavailable")
    if Config.misc_thirdperson:
        Config.misc_thirdperson = False
        notices.append("Third Person Mode is unavailable")
    if Config.misc_hitsound != 0:
        Config.misc_hitsound = 0
        notices.append("Hit Confirmation is unavailable")
    if Config.skin_enabled != skin_manager.skin_config_enabled:
        Config.skin_enabled = skin_manager.skin_config_enabled
    Config.contract_status = notices[0] if notices else "OK"

def set_runtime_error(message):
    Config.runtime_error = message
    Config.runtime_error_time = time.time()

TABS = [
    ("Legitbot", " [+] "),
    ("Visuals", " [*] "),
    ("Players", " [@] "),
    ("World", " [#] "),
    ("Misc", " [&] "),
    ("Inventory", " [I] "),
    ("Skins", " [$] "),
    ("Scripts", " [S] "),
    ("Configs", " [%] "),
    ("Exit", " [X] ")
]

show_menu = True

def set_window_properties(window):
    """Sets window to be topmost, layered and hidden from taskbar"""
    hwnd = glfw.get_win32_window(window)
    user32 = ctypes.windll.user32
    dwmapi = ctypes.windll.dwmapi
    
    # Aggressive styles: Layered, Topmost, and NO TASKBAR (ToolWindow)
    ex_style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
    user32.SetWindowLongW(hwnd, GWL_EXSTYLE, ex_style | WS_EX_LAYERED | WS_EX_TOPMOST | WS_EX_TOOLWINDOW)
    
    # Extend Frame into Client Area for transparency support
    margins = (ctypes.c_int * 4)(-1, -1, -1, -1)
    dwmapi.DwmExtendFrameIntoClientArea(hwnd, ctypes.byref(margins))
    
    # Set Alpha handling (LWA_ALPHA method)
    user32.SetLayeredWindowAttributes(hwnd, 0, 255, LWA_ALPHA)

def setup_style():
    """Dark/Red Professional Theme"""
    style = imgui.get_style()
    style.window_rounding = 0.0
    style.child_rounding = 4.0
    style.frame_rounding = 2.0
    style.grab_rounding = 2.0
    style.window_padding = (0, 0)
    style.item_spacing = (15, 12)
    style.window_border_size = 0.0
    
    colors = style.colors
    colors[imgui.COLOR_WINDOW_BACKGROUND] = (0.06, 0.06, 0.06, 1.0)
    colors[imgui.COLOR_CHILD_BACKGROUND] = (0.08, 0.08, 0.08, 1.0)
    colors[imgui.COLOR_POPUP_BACKGROUND] = (0.09, 0.09, 0.09, 1.0)
    colors[imgui.COLOR_FRAME_BACKGROUND] = (0.1, 0.1, 0.1, 1.0)
    colors[imgui.COLOR_FRAME_BACKGROUND_HOVERED] = (0.15, 0.15, 0.15, 1.0)
    colors[imgui.COLOR_FRAME_BACKGROUND_ACTIVE] = (0.2, 0.2, 0.2, 1.0)
    
    accent = (0.85, 0.0, 0.0, 1.0)
    colors[imgui.COLOR_CHECK_MARK] = accent
    colors[imgui.COLOR_SLIDER_GRAB] = accent
    colors[imgui.COLOR_SLIDER_GRAB_ACTIVE] = (1.0, 0.1, 0.1, 1.0)
    colors[imgui.COLOR_BUTTON] = (0.12, 0.12, 0.12, 1.0)
    colors[imgui.COLOR_BUTTON_HOVERED] = accent
    colors[imgui.COLOR_BUTTON_ACTIVE] = (1.0, 0.1, 0.1, 1.0)
    colors[imgui.COLOR_HEADER] = (0.15, 0.15, 0.15, 1.0)
    colors[imgui.COLOR_HEADER_HOVERED] = accent
    colors[imgui.COLOR_HEADER_ACTIVE] = (1.0, 0.1, 0.1, 1.0)
    colors[imgui.COLOR_TEXT] = (0.95, 0.95, 0.95, 1.0)
    colors[imgui.COLOR_TEXT_DISABLED] = (0.45, 0.45, 0.45, 1.0)

def draw_background():
    """Animated particle background for the menu"""
    draw_list = imgui.get_window_draw_list()
    win_pos = imgui.get_window_position()
    
    # Update and draw particles
    for p in Config.bg_particles:
        # Movement
        p['x'] += p['dx']
        p['y'] += p['dy']
        
        # Bounce
        if p['x'] < 0 or p['x'] > Config.menu_width: p['dx'] *= -1
        if p['y'] < 0 or p['y'] > Config.menu_height: p['dy'] *= -1
        
        abs_x, abs_y = win_pos.x + p['x'], win_pos.y + p['y']
        
        # Draw particle
        draw_list.add_circle_filled(abs_x, abs_y, 1.5, imgui.get_color_u32_rgba(0.85, 0.0, 0.0, 0.15))
        
        # Connect particles
        for p2 in Config.bg_particles:
            dist = math.sqrt((p['x']-p2['x'])**2 + (p['y']-p2['y'])**2)
            if dist < 100:
                alpha = (1.0 - (dist / 100)) * 0.1
                draw_list.add_line(abs_x, abs_y, win_pos.x + p2['x'], win_pos.y + p2['y'], 
                                 imgui.get_color_u32_rgba(0.85, 0.0, 0.0, alpha), 1.0)

def draw_sidebar():
    imgui.push_style_color(imgui.COLOR_CHILD_BACKGROUND, 0.05, 0.05, 0.05, 1.0)
    imgui.begin_child("sidebar", 180, 0, border=False)
    
    imgui.spacing()
    imgui.indent(15)
    imgui.push_style_color(imgui.COLOR_TEXT, 0.85, 0.0, 0.0, 1.0)
    imgui.text("Misiu")
    imgui.same_line(0, 0)
    imgui.push_style_color(imgui.COLOR_TEXT, 1.0, 1.0, 1.0, 1.0)
    imgui.text("Sense")
    imgui.pop_style_color(2)
    imgui.unindent(15)
    
    imgui.spacing()
    imgui.separator()
    imgui.spacing()
    
    for i, (name, icon) in enumerate(TABS):
        is_active = (Config.active_tab == i)
        is_target = (Config.target_tab == i)
        
        # Draw active line
        if is_active or (Config.animating and is_target):
            line_alpha = Config.tab_alpha if is_target else (1.0 - Config.tab_alpha)
            dl = imgui.get_window_draw_list()
            pos = imgui.get_cursor_screen_pos()
            dl.add_rect_filled(pos.x, pos.y, pos.x + 5, pos.y + 40, imgui.get_color_u32_rgba(0.85, 0.0, 0.0, line_alpha))
        
        if imgui.selectable(f"  {icon}  {name}", is_active or is_target, height=40)[0]:
            if name == "Exit":
                os._exit(0)
            if Config.active_tab != i:
                Config.target_tab = i
                Config.animating = True
                Config.tab_alpha = 0.0
                
    imgui.end_child()
    imgui.pop_style_color()

def save_settings():
    """Saves all Config attributes to settings.json"""
    config_data = {}
    for attr in dir(Config):
        if not attr.startswith("__") and not callable(getattr(Config, attr)):
            val = getattr(Config, attr)
            if attr in ["bg_particles", "save_notification_time", "runtime_error", "runtime_error_time", "contract_status"]: continue
            config_data[attr] = val
    
    # Add skin manager configuration
    skin_config = skin_manager.save_config()
    config_data.update(skin_config)
    
    try:
        with open("settings.json", "w") as f:
            json.dump(config_data, f, indent=4)
        Config.save_notification_time = time.time()
    except Exception as e:
        print(f"Error saving config: {e}")
        set_runtime_error(f"Config save error: {str(e)[:80]}")

def load_settings():
    """Loads all Config attributes from settings.json"""
    if os.path.exists("settings.json"):
        try:
            with open("settings.json", "r") as f:
                config_data = json.load(f)
                for key, value in config_data.items():
                    if hasattr(Config, key):
                        # Handle special cases like color tuples
                        if key == "player_box_color" and isinstance(value, list):
                            setattr(Config, key, tuple(value))
                        else:
                            setattr(Config, key, value)
                    
                # Load skin manager configuration
                skin_manager.load_config(config_data)
                apply_config_contracts()
                
        except Exception as e:
            print(f"Error loading config: {e}")
            set_runtime_error(f"Config load error: {str(e)[:80]}")

def draw_topbar():
    imgui.push_style_color(imgui.COLOR_CHILD_BACKGROUND, 0.07, 0.07, 0.07, 1.0)
    imgui.begin_child("topbar", 0, 92, border=False)
    
    imgui.indent(20)
    imgui.spacing()
    
    _, Config.master_switch = imgui.checkbox("Master Control", Config.master_switch)
    
    imgui.same_line(220)
    imgui.text_disabled(f"Engine: {Config.engine_status}")
    imgui.same_line(460)
    imgui.text_disabled(f"Contract: {Config.contract_status}")
    
    imgui.same_line(500)
    if imgui.button(" Save Settings", 130, 25):
        save_settings()
        
    # Notification logic
    if time.time() - Config.save_notification_time < 2.0: # Show for 2 seconds
        imgui.same_line(640)
        imgui.push_style_color(imgui.COLOR_TEXT, 0.0, 1.0, 0.0, 1.0) # Green
        imgui.text("✓ Saved!")
        imgui.pop_style_color()
    if Config.runtime_error and (time.time() - Config.runtime_error_time < 3.0):
        imgui.push_style_color(imgui.COLOR_TEXT, 1.0, 0.35, 0.35, 1.0)
        imgui.text_wrapped(Config.runtime_error)
        imgui.pop_style_color()
        
    imgui.unindent(20)
    imgui.end_child()
    imgui.pop_style_color()

def draw_overlays():
    """Draws Watermark and Spectator List"""
    if not Config.master_switch: return
    
    draw_list = imgui.get_background_draw_list()
    
    # 1. Watermark
    if Config.misc_watermark:
        text = "MisiuSense | External | CS2"
        # Draw dark background box for watermark
        draw_list.add_rect_filled(10, 10, 250, 35, imgui.get_color_u32_rgba(0.05, 0.05, 0.05, 0.8), 4.0)
        draw_list.add_rect(10, 10, 250, 35, imgui.get_color_u32_rgba(0.85, 0.0, 0.0, 1.0), 4.0)
        draw_list.add_text(25, 15, imgui.get_color_u32_rgba(1, 1, 1, 1), text)

    # 2. Spectator List (Placeholder logic)
    if Config.misc_spectators:
        # In external, finding real spectators is hard, so we show a placeholder UI
        draw_list.add_rect_filled(10, 50, 200, 80, imgui.get_color_u32_rgba(0.05, 0.05, 0.05, 0.8), 4.0)
        draw_list.add_text(20, 55, imgui.get_color_u32_rgba(0.85, 0.0, 0.0, 1.0), "Spectators")
        draw_list.add_text(20, 75, imgui.get_color_u32_rgba(0.6, 0.6, 0.6, 1.0), "No one watching.")

def render_menu(window):
    apply_config_contracts()
    # Match the window size
    imgui.set_next_window_size(Config.menu_width, Config.menu_height, condition=imgui.FIRST_USE_EVER)
    
    flags = imgui.WINDOW_NO_TITLE_BAR | imgui.WINDOW_NO_RESIZE | imgui.WINDOW_NO_COLLAPSE
    imgui.begin("MenuWindow", True, flags)
    
    # Draw animated background
    draw_background()
    
    # Sync GLFW window position with ImGui menu drag
    pos = imgui.get_window_position()
    if pos.x != 0 or pos.y != 0:
        glfw_pos = glfw.get_window_pos(window)
        glfw.set_window_pos(window, glfw_pos[0] + int(pos.x), glfw_pos[1] + int(pos.y))
        imgui.set_window_position(0, 0)
    
    draw_sidebar()
    imgui.same_line(0, 0)
    
    imgui.begin_child("content_area", 0, 0, border=False)
    draw_topbar()
    imgui.spacing()
    
    # --- Animation Logic ---
    current_time = time.time()
    delta_time = current_time - Config.last_frame_time
    Config.last_frame_time = current_time
    
    if Config.animating:
        Config.tab_alpha += delta_time * 5.0 # Szybkość animacji
        if Config.tab_alpha >= 1.0:
            Config.tab_alpha = 1.0
            Config.active_tab = Config.target_tab
            Config.animating = False
    
    # Apply alpha to the whole content area
    imgui.push_style_var(imgui.STYLE_ALPHA, Config.tab_alpha)
    
    imgui.indent(25)
    
    display_tab = Config.target_tab if Config.animating else Config.active_tab
    
    if display_tab == 0: # Legitbot
        imgui.columns(2, border=False)
        imgui.set_column_width(0, 360)
        
        imgui.push_style_color(imgui.COLOR_CHILD_BACKGROUND, 0.1, 0.1, 0.1, 1.0)
        imgui.begin_child("aim_box", 0, 450, border=True)
        imgui.indent(10)
        imgui.text_disabled("Targeting Assistance")
        imgui.separator()
        _, Config.legit_enabled = imgui.checkbox("Enable Aim Assist", Config.legit_enabled)
        
        imgui.push_item_width(120)
        _, Config.legit_fov = imgui.slider_float("Field of View", Config.legit_fov, 0.0, 30.0, "%.2f")
        _, Config.legit_smooth = imgui.slider_float("Smoothing Factor", Config.legit_smooth, 1.0, 20.0, "%.2f")
        
        _, Config.legit_priority = imgui.combo("Target Selection", Config.legit_priority, ["Crosshair", "Distance", "FOV"])
        imgui.pop_item_width()
        
        imgui.spacing()
        
        imgui.begin_child("aim_status", 360, 90, border=True)
        imgui.indent(10)
        imgui.text_disabled("Aim Status")
        imgui.separator()
        imgui.text(f"Engine: {Config.engine_status}")
        imgui.text(f"Aimbot Active: {'Yes' if Config.legitbot_running else 'No'}")
        imgui.push_item_width(140)
        _, Config.legit_aim_key = imgui.combo("Aim Key", Config.legit_aim_key, ["LMB", "RMB", "ALT"])
        imgui.pop_item_width()
        imgui.unindent(10)
        imgui.end_child()
        imgui.text_disabled("Auto Fire Options")
        imgui.separator()
        _, Config.legit_autofire = imgui.checkbox("Triggerbot Enabled", Config.legit_autofire)
        imgui.push_item_width(120)
        _, Config.legit_hitchance = imgui.slider_int("Trigger Accuracy", Config.legit_hitchance, 0, 100, "%d%%")
        _, Config.legit_trigger_delay_ms = imgui.slider_int("Trigger Delay ms", Config.legit_trigger_delay_ms, 1, 200, "%d")
        imgui.pop_item_width()

        imgui.unindent(10)
        imgui.end_child()
        
        imgui.next_column()
        
        imgui.begin_child("recoil_box", 0, 450, border=True)
        imgui.indent(10)
        imgui.text_disabled("Recoil Control (RCS)")
        imgui.separator()
        
        imgui.push_item_width(120)
        _, Config.legit_recoil_x = imgui.slider_float("Horizontal Control", Config.legit_recoil_x, 0.0, 1.0, "%.2f")
        _, Config.legit_recoil_y = imgui.slider_float("Vertical Control", Config.legit_recoil_y, 0.0, 1.0, "%.2f")
        imgui.pop_item_width()
        
        imgui.spacing()
        imgui.text_disabled("Legit Assist Config")
        imgui.separator()
        imgui.text("Current weapon settings will be applied")
        imgui.text("automatically based on active item.")
        
        imgui.unindent(10)
        imgui.end_child()
        imgui.pop_style_color()
        imgui.columns(1)
        
    elif display_tab == 1: # Visuals
        imgui.columns(2, border=False)
        imgui.set_column_width(0, 360)
        imgui.push_style_color(imgui.COLOR_CHILD_BACKGROUND, 0.1, 0.1, 0.1, 1.0)
        imgui.begin_child("esp_main", 0, 500, border=True)
        imgui.indent(10)
        imgui.text_disabled("Player Visualization")
        imgui.separator()
        _, Config.esp_enabled = imgui.checkbox("Master Visuals", Config.esp_enabled)
        _, Config.esp_box = imgui.checkbox("Bounding Player Boxes", Config.esp_box)
        
        imgui.push_item_width(120)
        _, Config.esp_box_type = imgui.combo("Box Rendering", Config.esp_box_type, ["Full Square", "Cornered", "3D Projection"])
        imgui.pop_item_width()
        
        _, Config.esp_name = imgui.checkbox("Display Player Tags", Config.esp_name)
        _, Config.esp_health = imgui.checkbox("Vitality Status Bar", Config.esp_health)
        _, Config.esp_weapon = imgui.checkbox("Show Equipped Weapon", Config.esp_weapon)
        _, Config.esp_distance = imgui.checkbox("Distance Proximity Info", Config.esp_distance)
        _, Config.esp_skeleton = imgui.checkbox("Player Bone Skeleton", Config.esp_skeleton)
        imgui.text_disabled("Player Bone Skeleton is currently unavailable.")
        imgui.unindent(10)
        imgui.end_child()
        
        imgui.next_column()
        
        imgui.begin_child("esp_fx", 0, 500, border=True)
        imgui.indent(10)
        imgui.text_disabled("Effects & Models")
        imgui.separator()
        _, Config.esp_chams = imgui.checkbox("Wallhack Chams", Config.esp_chams)
        _, Config.esp_glow = imgui.checkbox("Silhouette Glow FX", Config.esp_glow)
        imgui.text_disabled("Chams and Glow are currently unavailable.")
        imgui.spacing()
        imgui.text_disabled("Environment Effects")
        imgui.separator()
        
        imgui.push_item_width(120)
        _, Config.esp_nightmode = imgui.slider_float("Environment Darkening", Config.esp_nightmode, 0.0, 1.0)
        imgui.pop_item_width()
        imgui.text_disabled("Environment Darkening is managed in World tab.")
        
        imgui.unindent(10)
        imgui.end_child()
        imgui.pop_style_color()
        imgui.columns(1)
        
    elif display_tab == 2: # Players
        imgui.columns(2, border=False)
        imgui.set_column_width(0, 360)
        imgui.push_style_color(imgui.COLOR_CHILD_BACKGROUND, 0.1, 0.1, 0.1, 1.0)
        imgui.begin_child("player_filters", 0, 300, border=True)
        imgui.indent(10)
        imgui.text_disabled("Player Filtering")
        imgui.separator()
        _, Config.player_enemy_only = imgui.checkbox("Enemy Only", Config.player_enemy_only)
        _, Config.player_show_team = imgui.checkbox("Show Teammates", Config.player_show_team)
        _, Config.player_show_local = imgui.checkbox("Show Local Player", Config.player_show_local)
        _, Config.player_dormant = imgui.checkbox("Show Dormant Players", Config.player_dormant)
        _, Config.player_offscreen = imgui.checkbox("Offscreen Indicators", Config.player_offscreen)
        imgui.text_disabled("Local/Dormant/Offscreen options are unavailable.")
        imgui.unindent(10)
        imgui.end_child()
        
        imgui.next_column()
        
        imgui.begin_child("player_styles", 0, 300, border=True)
        imgui.indent(10)
        imgui.text_disabled("Style Overrides")
        imgui.separator()
        imgui.push_item_width(120)
        _, Config.player_health_type = imgui.combo("Health Display", Config.player_health_type, ["Bar", "Text", "Both"])
        _, Config.player_box_color = imgui.color_edit4("Custom Box Color", *Config.player_box_color)
        imgui.pop_item_width()
        imgui.unindent(10)
        imgui.end_child()
        imgui.pop_style_color()
        imgui.columns(1)
        
    elif display_tab == 3: # World
        imgui.columns(2, border=False)
        imgui.set_column_width(0, 360)
        imgui.push_style_color(imgui.COLOR_CHILD_BACKGROUND, 0.1, 0.1, 0.1, 1.0)
        imgui.begin_child("world_env", 0, 350, border=True)
        imgui.indent(10)
        imgui.text_disabled("Environment Settings")
        imgui.separator()
        imgui.push_item_width(120)
        _, Config.world_nightmode = imgui.slider_float("Nightmode Intensity", Config.world_nightmode, 0.0, 1.0)
        _, Config.world_skybox = imgui.combo("Skybox Override", Config.world_skybox, ["Default", "Night", "Clear", "Sunset"])
        imgui.pop_item_width()
        imgui.text(f"DarkSky: {'ON' if Config.world_nightmode > 0.01 else 'OFF'}")
        _, Config.world_fog = imgui.checkbox("Enable Atmosphere Fog", Config.world_fog)
        imgui.text_disabled("Skybox and Fog options are currently unavailable.")
        if Config.world_fog:
            imgui.push_item_width(120)
            _, Config.world_fog_density = imgui.slider_float("Fog Density", Config.world_fog_density, 0.0, 1.0)
            imgui.pop_item_width()
        imgui.unindent(10)
        imgui.end_child()
        
        imgui.next_column()
        
        imgui.begin_child("world_removals", 0, 350, border=True)
        imgui.indent(10)
        imgui.text_disabled("Effect Removals")
        imgui.separator()
        _, Config.world_no_smoke = imgui.checkbox("No Volumetric Smoke", Config.world_no_smoke)
        _, Config.world_no_flash = imgui.checkbox("No Flashbang Blindness", Config.world_no_flash)
        imgui.text_disabled("Smoke/Flash removal options are unavailable.")
        imgui.unindent(10)
        imgui.end_child()
        imgui.pop_style_color()
        imgui.columns(1)
        
    elif display_tab == 4: # Misc
        imgui.columns(2, border=False)
        imgui.set_column_width(0, 360)
        imgui.push_style_color(imgui.COLOR_CHILD_BACKGROUND, 0.1, 0.1, 0.1, 1.0)
        imgui.begin_child("mov_box", 0, 500, border=True)
        imgui.indent(10)
        imgui.text_disabled("Movement Utilities")
        imgui.separator()
        _, Config.misc_bhop = imgui.checkbox("Auto BunnyHop Script", Config.misc_bhop)
        _, Config.misc_autostrafe = imgui.checkbox("Directional Auto Strafer", Config.misc_autostrafe)
        imgui.text_disabled("Directional Auto Strafer is unavailable.")
        imgui.spacing()
        imgui.text_disabled("Camera Options")
        imgui.separator()
        
        imgui.push_item_width(120)
        _, Config.misc_fov = imgui.slider_float("Field of View", Config.misc_fov, 60.0, 145.0)
        _, Config.misc_viewmodel_fov = imgui.slider_float("Viewmodel FOV", Config.misc_viewmodel_fov, 50.0, 120.0)
        imgui.pop_item_width()
        
        _, Config.misc_thirdperson = imgui.checkbox("Third Person Mode", Config.misc_thirdperson)
        imgui.text_disabled("Third Person Mode is unavailable.")
        imgui.unindent(10)
        imgui.end_child()
        
        imgui.next_column()
        
        imgui.begin_child("ui_box", 0, 500, border=True)
        imgui.indent(10)
        imgui.text_disabled("Interface & Feedback")
        imgui.separator()
        _, Config.misc_watermark = imgui.checkbox("Display Watermark", Config.misc_watermark)
        _, Config.misc_spectators = imgui.checkbox("Spectator List", Config.misc_spectators)
        imgui.push_item_width(120)
        _, Config.misc_hitsound = imgui.combo("Hit Confirmation", Config.misc_hitsound, ["None", "Metallic", "Bell"])
        imgui.text_disabled("Hit Confirmation is unavailable.")
        imgui.pop_item_width()
        imgui.unindent(10)
        imgui.end_child()
        imgui.pop_style_color()
        imgui.columns(1)

    elif display_tab == 5: # Inventory
        imgui.push_style_color(imgui.COLOR_CHILD_BACKGROUND, 0.1, 0.1, 0.1, 1.0)
        imgui.begin_child("inventory_manager", 360, 400, border=True)
        imgui.indent(10)
        imgui.text_disabled("Inventory Manager")
        imgui.separator()
        imgui.text("Weapon Loadout:")
        imgui.button("AK-47 | Empress", 200, 30)
        imgui.button("AWP | Dragon Lore", 200, 30)
        imgui.button("Knife | Doppler", 200, 30)
        imgui.spacing()
        imgui.text_disabled("Note: Visual only inventory changes.")
        imgui.unindent(10)
        imgui.end_child()
        imgui.pop_style_color()
        
    elif display_tab == 6: # Skins
        imgui.push_style_color(imgui.COLOR_CHILD_BACKGROUND, 0.1, 0.1, 0.1, 1.0)
        
        # Main skin settings
        imgui.begin_child("skin_master", 360, 150, border=True)
        imgui.indent(10)
        imgui.text_disabled("Skin Customization")
        imgui.separator()
        
        # Enable skin changer
        changed, skin_manager.skin_config_enabled = imgui.checkbox("Enable Skin Changer", skin_manager.skin_config_enabled)
        if changed and skin_manager.skin_config_enabled:
            Config.skin_changer_status = "Active"
        elif changed and not skin_manager.skin_config_enabled:
            Config.skin_changer_status = "Disabled"
            
        imgui.same_line(200)
        imgui.text(f"Status: {Config.skin_changer_status}")
        
        imgui.push_item_width(120)
        _, Config.skin_knife_type = imgui.combo("Knife Type", Config.skin_knife_type, list(skin_manager.knife_types.values()))
        _, Config.skin_gloves_type = imgui.combo("Glove Type", Config.skin_gloves_type, list(skin_manager.glove_types.values()))
        imgui.pop_item_width()
        imgui.text_disabled("Knife/Glove model override is unavailable.")
        
        if imgui.button("Apply All Skins", 120, 25):
            Config.skin_changer_status = "Applying..."
            Config.skin_apply_requested = True
            Config.skin_apply_request_time = time.time()
            
        imgui.same_line()
        if imgui.button("Reset to Default", 120, 25):
            # Reset all skins to default
            skin_manager.current_skins.clear()
            Config.skin_apply_requested = False
            Config.skin_changer_status = "Reset to Default"
            
        imgui.unindent(10)
        imgui.end_child()
        
        imgui.spacing()
        
        # Weapon selection and configuration
        imgui.begin_child("weapon_config", 360, 400, border=True)
        imgui.indent(10)
        imgui.text_disabled("Weapon Configuration")
        imgui.separator()
        
        # Weapon category selection
        imgui.push_item_width(150)
        weapon_categories = ["Pistols", "Rifles", "SMG", "Heavy", "Snipers", "Knives"]
        _, Config.skin_weapon_category = imgui.combo("Weapon Category", getattr(Config, 'skin_weapon_category', 0), weapon_categories)
        imgui.pop_item_width()
        
        # Get weapons for selected category
        category_weapons = []
        category_weapon_names = []
        
        if getattr(Config, 'skin_weapon_category', 0) == 0: # Pistols
            category_weapons = ["weapon_deagle", "weapon_elite", "weapon_fiveseven", "weapon_glock", "weapon_p250", "weapon_tec9", "weapon_usp_silencer", "weapon_p2000", "weapon_cz75a", "weapon_revolver"]
        elif getattr(Config, 'skin_weapon_category', 0) == 1: # Rifles
            category_weapons = ["weapon_ak47", "weapon_m4a1", "weapon_m4a1_silencer", "weapon_aug", "weapon_sg556", "weapon_famas", "weapon_galilar"]
        elif getattr(Config, 'skin_weapon_category', 0) == 2: # SMG
            category_weapons = ["weapon_mac10", "weapon_mp7", "weapon_ump45", "weapon_p90", "weapon_bizon", "weapon_mp9", "weapon_mp5sd"]
        elif getattr(Config, 'skin_weapon_category', 0) == 3: # Heavy
            category_weapons = ["weapon_nova", "weapon_m249", "weapon_sawedoff", "weapon_negev", "weapon_mag7", "weapon_xm1014"]
        elif getattr(Config, 'skin_weapon_category', 0) == 4: # Snipers
            category_weapons = ["weapon_awp", "weapon_scar20", "weapon_ssg08", "weapon_g3sg1"]
        elif getattr(Config, 'skin_weapon_category', 0) == 5: # Knives
            category_weapons = ["weapon_knife", "weapon_knife_m9_bayonet", "weapon_bayonet", "weapon_knife_karambit", "weapon_knife_butterfly"]
        
        # Get weapon names
        for weapon in category_weapons:
            if weapon in skin_manager.skin_database:
                category_weapon_names.append(skin_manager.skin_database[weapon]["name"])
            else:
                category_weapon_names.append(weapon.replace("weapon_", "").title())
        
        if category_weapon_names:
            imgui.push_item_width(150)
            _, Config.skin_selected_weapon = imgui.combo("Select Weapon", getattr(Config, 'skin_selected_weapon', 0), category_weapon_names)
            imgui.pop_item_width()
            
            if category_weapons and getattr(Config, 'skin_selected_weapon', 0) < len(category_weapons):
                selected_weapon = category_weapons[getattr(Config, 'skin_selected_weapon', 0)]
                weapon_info = skin_manager.get_weapon_info(selected_weapon)
                current_config = skin_manager.get_skin_config(selected_weapon)
                
                # Skin selection
                skin_names = list(weapon_info["skins"].values())
                skin_ids = list(weapon_info["skins"].keys())
                
                if skin_names:
                    # Find current skin index
                    current_skin_index = 0
                    if selected_weapon in skin_manager.current_skins:
                        current_paint_kit = skin_manager.current_skins[selected_weapon]["paint_kit"]
                        if current_paint_kit in skin_ids:
                            current_skin_index = skin_ids.index(current_paint_kit)
                    
                    imgui.push_item_width(200)
                    changed, new_skin_index = imgui.combo("Skin", current_skin_index, skin_names)
                    imgui.pop_item_width()
                    
                    if changed:
                        new_paint_kit = skin_ids[new_skin_index]
                        skin_manager.set_skin(selected_weapon, new_paint_kit, 
                                            current_config["wear"], 
                                            current_config["seed"], 
                                            current_config["stattrak"], 
                                            current_config["quality"])
                    
                    # Skin settings
                    imgui.spacing()
                    imgui.text_disabled("Skin Settings")
                    imgui.separator()
                    
                    # Apply current config values
                    if selected_weapon in skin_manager.current_skins:
                        current_config = skin_manager.current_skins[selected_weapon]
                        
                        imgui.push_item_width(120)
                        wear_changed, new_wear = imgui.slider_float("Wear Float", current_config["wear"], 0.0, 1.0, "%.3f")
                        seed_changed, new_seed = imgui.input_int("Seed", current_config["seed"])
                        stattrak_changed, new_stattrak = imgui.input_int("StatTrak", current_config["stattrak"])
                        imgui.pop_item_width()
                        
                        if wear_changed:
                            current_config["wear"] = new_wear
                        if seed_changed:
                            current_config["seed"] = new_seed
                        if stattrak_changed:
                            current_config["stattrak"] = new_stattrak
                    
                    # Apply to current weapon button
                    imgui.spacing()
                    if imgui.button("Apply to Current Weapon", 180, 25):
                        Config.skin_changer_status = "Applying..."
                        Config.skin_apply_requested = True
                        Config.skin_apply_request_time = time.time()
                        
        imgui.unindent(10)
        imgui.end_child()
        
        imgui.pop_style_color()

    elif display_tab == 7: # Scripts
        imgui.push_style_color(imgui.COLOR_CHILD_BACKGROUND, 0.1, 0.1, 0.1, 1.0)
        imgui.begin_child("scripts_manager", 360, 400, border=True)
        imgui.indent(10)
        imgui.text_disabled("Python Scripts (Lua API Emulator)")
        imgui.separator()
        imgui.text("Active Scripts:")
        imgui.text_disabled("- auto_nade_helper.py")
        imgui.text_disabled("- movement_recorder.py")
        if imgui.button("Load New Script", 200, 25): pass
        imgui.unindent(10)
        imgui.end_child()
        imgui.pop_style_color()
        
    elif display_tab == 8: # Configs
        imgui.push_style_color(imgui.COLOR_CHILD_BACKGROUND, 0.1, 0.1, 0.1, 1.0)
        imgui.begin_child("config_manager", 360, 400, border=True)
        imgui.indent(10)
        imgui.text_disabled("Configuration Manager")
        imgui.separator()
        _, Config.config_name = imgui.input_text("Config Name", Config.config_name, 32)
        imgui.spacing()
        if imgui.button("Save Configuration", 150, 25): save_settings()
        imgui.same_line()
        if imgui.button("Load Configuration", 150, 25): load_settings()
        imgui.spacing()
        if imgui.button("Share to Clipboard", 250, 25): pass
        imgui.unindent(10)
        imgui.end_child()
        imgui.pop_style_color();

    imgui.unindent(25)
    imgui.pop_style_var() # Pop STYLE_ALPHA
    imgui.end_child() # Always call EndChild for content_area
    imgui.end()

def main():
    if not glfw.init():
        sys.exit(1)

    glfw.window_hint(glfw.DECORATED, False)
    glfw.window_hint(glfw.FLOATING, True)
    glfw.window_hint(glfw.RESIZABLE, False)
    glfw.window_hint(glfw.TRANSPARENT_FRAMEBUFFER, True)
    glfw.window_hint(glfw.SAMPLES, 4)

    monitor = glfw.get_primary_monitor()
    mode = glfw.get_video_mode(monitor)
    start_x = (mode.size.width - Config.menu_width) // 2
    start_y = (mode.size.height - Config.menu_height) // 2

    window = glfw.create_window(Config.menu_width, Config.menu_height, "SenseMenu", None, None)
    if not window:
        glfw.terminate()
        sys.exit(1)

    glfw.make_context_current(window)
    glfw.swap_interval(1)
    glfw.set_window_pos(window, start_x, start_y)

    set_window_properties(window)

    imgui.create_context()
    impl = GlfwRenderer(window)
    io = imgui.get_io()
    
    font_path = "C:/Windows/Fonts/segoeui.ttf"
    if os.path.exists(font_path):
        io.fonts.add_font_from_file_ttf(font_path, 18)
    
    setup_style()

    # --- Load Settings ---
    load_settings()

    # --- Start Cheat Engine Thread (Native Python) ---
    cheat_thread = threading.Thread(target=cheat_loop, daemon=True)
    cheat_thread.start()

    last_insert_state = False
    global show_menu

    while not glfw.window_should_close(window):
        glfw.poll_events()
        impl.process_inputs()

        # Insert Key Toggle
        current_insert_state = ctypes.windll.user32.GetAsyncKeyState(VK_INSERT) & 0x8000
        if current_insert_state and not last_insert_state:
            show_menu = not show_menu
            if show_menu:
                glfw.show_window(window)
                glfw.focus_window(window)
            else:
                glfw.hide_window(window)
        last_insert_state = current_insert_state

        if not show_menu:
            time.sleep(0.01)
            continue

        imgui.new_frame()
        draw_overlays() # Call overlays (watermark etc)
        render_menu(window)
        
        glClearColor(0, 0, 0, 0)
        glClear(GL_COLOR_BUFFER_BIT)
        imgui.render()
        impl.render(imgui.get_draw_data())
        glfw.swap_buffers(window)

    impl.shutdown()
    glfw.terminate()

if __name__ == "__main__":
    main()
