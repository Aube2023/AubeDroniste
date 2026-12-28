"""drones_illustrations.py : dessiner en 3D (Blender) les images génériques des
drones de la flotte, montrées quand un pilote n'a pas mis de photo de son appareil.

Pourquoi : la plupart des drones déclarés n'ont pas de photo ; les photos des
fabricants (DJI, Autel...) sont protégées par le droit d'auteur et les photos
libres ne couvrent pas les modèles récents. On dessine donc NOS images, sans
marque ni logo, une par famille d'appareils (services.drone_illustration
choisit la famille d'après le modèle saisi, sinon la catégorie).

Mode d'emploi (sur le Mac, Blender installé) :
    /Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup \
        -P tools/drones_illustrations.py -- <dossier_png> [famille ...]
    .venv/bin/python tools/drones_illustrations.py composer <dossier_png> static/img/drones
Le premier rend chaque famille en PNG transparent (ombre au sol comprise) ; le
second recadre, pose sur un fond de studio clair et écrit static/img/drones/<famille>.webp.
Familles : micro compact enterprise survey cinema agri cargo fpv cinewhoop vtol.
"""
import math
import os
import sys

FAMILLES = ["micro", "compact", "enterprise", "survey", "cinema", "agri", "cargo", "fpv", "cinewhoop", "vtol"]


# --------------------------------------------------------------------------
# Partie Blender
# --------------------------------------------------------------------------

def _blender_main(argv):
    import bpy
    from mathutils import Vector

    sortie = argv[0]
    familles = argv[1:] or FAMILLES
    os.makedirs(sortie, exist_ok=True)

    def mat(nom, rgb, metal=0.0, rough=0.4, coat=0.0, emit=None):
        m = bpy.data.materials.new(nom)
        m.use_nodes = True
        b = m.node_tree.nodes["Principled BSDF"]
        b.inputs["Base Color"].default_value = (*rgb, 1)
        b.inputs["Metallic"].default_value = metal
        b.inputs["Roughness"].default_value = rough
        if coat:
            b.inputs["Coat Weight"].default_value = coat
        if emit:
            b.inputs["Emission Color"].default_value = (*emit, 1)
            b.inputs["Emission Strength"].default_value = 4.0
        return m

    def lisse(o, bevel=0.0, seg=3, subsurf=0):
        if bevel:
            md = o.modifiers.new("biseau", "BEVEL")
            md.width = bevel
            md.segments = seg
            md.limit_method = "ANGLE"
            md.harden_normals = True
        if subsurf:
            s = o.modifiers.new("lisse", "SUBSURF")
            s.levels = subsurf
            s.render_levels = subsurf
        for p in o.data.polygons:
            p.use_smooth = True

    def poser(o, m):
        o.data.materials.append(m)
        return o

    def boite(taille, loc, m, bevel=0.01, rot=(0, 0, 0), subsurf=0, seg=3):
        bpy.ops.mesh.primitive_cube_add(size=1, location=loc, rotation=rot)
        o = bpy.context.object
        o.scale = taille
        bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
        lisse(o, bevel, seg, subsurf)
        return poser(o, m)

    def cylindre(r, h, loc, m, rot=(0, 0, 0), bevel=0.0, verts=48):
        bpy.ops.mesh.primitive_cylinder_add(radius=r, depth=h, location=loc, rotation=rot, vertices=verts)
        o = bpy.context.object
        lisse(o, bevel)
        return poser(o, m)

    def sphere(r, loc, m, echelle=(1, 1, 1)):
        bpy.ops.mesh.primitive_uv_sphere_add(radius=r, location=loc, segments=48, ring_count=24)
        o = bpy.context.object
        o.scale = echelle
        bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
        lisse(o)
        return poser(o, m)

    def tige(p0, p1, r, m, verts=32):
        p0, p1 = Vector(p0), Vector(p1)
        d = p1 - p0
        bpy.ops.mesh.primitive_cylinder_add(radius=r, depth=d.length, location=(p0 + p1) / 2, vertices=verts)
        o = bpy.context.object
        o.rotation_mode = "QUATERNION"
        o.rotation_quaternion = d.to_track_quat("Z", "Y")
        lisse(o)
        return poser(o, m)

    def bras_plat(p0, p1, larg, ep, m, bevel=0.004):
        p0, p1 = Vector(p0), Vector(p1)
        d = p1 - p0
        bpy.ops.mesh.primitive_cube_add(size=1, location=(p0 + p1) / 2)
        o = bpy.context.object
        o.scale = (larg, ep, d.length)
        bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
        o.rotation_mode = "QUATERNION"
        o.rotation_quaternion = d.to_track_quat("Z", "Y")
        lisse(o, bevel)
        return poser(o, m)

    def pale(R, m):
        """Pale effilée de la racine (x=0.08R) au bout (x=R), épaisseur fine."""
        n = 10
        verts, faces = [], []
        for j in range(n + 1):
            t = j / n
            x = R * (0.08 + 0.92 * t)
            corde = R * (0.13 * (1 - t) + 0.05 * t + 0.05 * math.sin(math.pi * t))
            dec = corde * 0.25 * t          # bord d'attaque qui recule vers le bout
            ep = R * 0.012 * (1 - 0.6 * t)
            for yy, zz in ((-corde / 2 - dec, -ep), (corde / 2 - dec, -ep), (corde / 2 - dec, ep), (-corde / 2 - dec, ep)):
                verts.append((x, yy, zz))
        for j in range(n):
            b0, b1 = 4 * j, 4 * (j + 1)
            for k in range(4):
                faces.append((b0 + k, b0 + (k + 1) % 4, b1 + (k + 1) % 4, b1 + k))
        faces.append((0, 3, 2, 1))
        faces.append((4 * n, 4 * n + 1, 4 * n + 2, 4 * n + 3))
        me = bpy.data.meshes.new("pale")
        me.from_pydata(verts, [], faces)
        me.update()
        o = bpy.data.objects.new("pale", me)
        bpy.context.collection.objects.link(o)
        s = o.modifiers.new("lisse", "SUBSURF")
        s.levels = s.render_levels = 1
        for p in me.polygons:
            p.use_smooth = True
        o.data.materials.append(m)
        return o

    def helice(centre, R, m_pale, m_moyeu, pales=2, phase=0.0, axe="Z"):
        """Hélice posée au point `centre`, dans le plan perpendiculaire à `axe`."""
        bpy.ops.object.empty_add(location=(0, 0, 0))
        pivot = bpy.context.object
        objs = [cylindre(R * 0.085, R * 0.07, (0, 0, 0), m_moyeu, bevel=R * 0.01)]
        for i in range(pales):
            a = phase + i * 2 * math.pi / pales
            o = pale(R, m_pale)
            o.rotation_euler = (math.radians(12), 0, a)
            objs.append(o)
        for o in objs:
            o.parent = pivot
        if axe == "Y":
            pivot.rotation_euler = (math.radians(90), 0, 0)
        pivot.location = centre
        return pivot

    def moteur(loc, r, h, m_cloche, m_stator=None, axe="Z"):
        x, y, z = loc
        rot = (math.radians(90), 0, 0) if axe == "Y" else (0, 0, 0)
        cylindre(r, h, loc, m_cloche, rot=rot, bevel=r * 0.15)
        if m_stator and axe == "Z":
            cylindre(r * 1.04, h * 0.25, (x, y, z - h * 0.35), m_stator, bevel=r * 0.05)

    # Matières
    GRIS_CLAIR = mat("gris_clair", (0.62, 0.64, 0.67), rough=0.38, coat=0.3)
    GRIS_FONCE = mat("gris_fonce", (0.075, 0.08, 0.088), rough=0.42, coat=0.25)
    BLANC = mat("blanc", (0.86, 0.87, 0.88), rough=0.3, coat=0.4)
    CARBONE = mat("carbone", (0.025, 0.026, 0.03), rough=0.32, coat=0.5)
    NOIR_MAT = mat("noir_mat", (0.02, 0.02, 0.022), rough=0.6)
    METAL = mat("metal", (0.55, 0.56, 0.58), metal=0.9, rough=0.28)
    VERRE = mat("verre", (0.01, 0.012, 0.02), rough=0.04, coat=1.0)
    INDIGO = mat("indigo", (0.16, 0.22, 0.6), metal=0.6, rough=0.3)
    ORANGE = mat("orange_cuivre", (0.75, 0.32, 0.08), metal=0.7, rough=0.3)
    KRAFT = mat("kraft", (0.52, 0.38, 0.22), rough=0.75)
    CUVE = mat("cuve", (0.88, 0.88, 0.85), rough=0.5)
    HELICE_CLAIRE = mat("helice_claire", (0.55, 0.57, 0.6), rough=0.35)
    HELICE_FPV = mat("helice_fpv", (0.25, 0.45, 0.85), rough=0.2, coat=0.6)
    LED_R = mat("led_r", (0.8, 0.05, 0.03), emit=(1.0, 0.08, 0.04))
    LED_V = mat("led_v", (0.05, 0.8, 0.2), emit=(0.1, 1.0, 0.3))

    def objectif(loc, r, m_bague, prof=0.02, axe="-Y"):
        x, y, z = loc
        cylindre(r * 1.18, prof, loc, m_bague, rot=(math.radians(90), 0, 0), bevel=r * 0.1)
        cylindre(r, prof * 0.4, (x, y - prof * 0.45, z), VERRE, rot=(math.radians(90), 0, 0))

    # ---- Familles ----------------------------------------------------------
    def compact(clair):
        corps_m = GRIS_CLAIR if clair else GRIS_FONCE
        h0 = 0.075
        boite((0.12, 0.25, 0.075), (0, 0, h0), corps_m, bevel=0.028, subsurf=1)
        boite((0.085, 0.13, 0.03), (0, 0.035, h0 + 0.045), corps_m, bevel=0.012, subsurf=1)
        # bras pliables : avant hauts, arrière bas
        for sx in (-1, 1):
            p0, p1 = (sx * 0.05, -0.07, h0 + 0.018), (sx * 0.2, -0.16, h0 + 0.012)
            bras_plat(p0, p1, 0.022, 0.016, corps_m)
            moteur((p1[0], p1[1], p1[2] + 0.018), 0.019, 0.026, corps_m, METAL)
            helice((p1[0], p1[1], p1[2] + 0.034), 0.105, HELICE_CLAIRE if not clair else GRIS_FONCE, corps_m, phase=0.6 * sx)
            sphere(0.006, (p1[0], p1[1] - 0.004, p1[2] - 0.012), LED_R if sx < 0 else LED_V)
            q0, q1 = (sx * 0.05, 0.08, h0 - 0.015), (sx * 0.2, 0.17, h0 - 0.02)
            bras_plat(q0, q1, 0.022, 0.016, corps_m)
            moteur((q1[0], q1[1], q1[2] + 0.018), 0.019, 0.026, corps_m, METAL)
            helice((q1[0], q1[1], q1[2] + 0.034), 0.105, HELICE_CLAIRE if not clair else GRIS_FONCE, corps_m, phase=-0.9 * sx)
            boite((0.012, 0.012, 0.03), (p1[0] * 0.9, p1[1] * 0.92, p1[2] - 0.03), corps_m, bevel=0.004)
        # nacelle + caméra à l'avant
        boite((0.04, 0.025, 0.02), (0, -0.13, h0 - 0.01), corps_m, bevel=0.006)
        boite((0.055, 0.045, 0.045), (0, -0.155, h0 - 0.02), GRIS_FONCE, bevel=0.012, subsurf=1)
        objectif((0, -0.18, h0 - 0.02), 0.014, METAL)
        # capteurs d'obstacles avant
        for sx in (-1, 1):
            sphere(0.006, (sx * 0.03, -0.124, h0 + 0.02), VERRE)

    def micro():
        h0 = 0.05
        boite((0.08, 0.17, 0.05), (0, 0, h0), GRIS_CLAIR, bevel=0.02, subsurf=1)
        for sx in (-1, 1):
            for sy, z in ((-1, h0 + 0.01), (1, h0 - 0.008)):
                p0 = (sx * 0.035, sy * 0.05, z)
                p1 = (sx * 0.14, sy * 0.12, z)
                bras_plat(p0, p1, 0.014, 0.011, GRIS_CLAIR)
                moteur((p1[0], p1[1], z + 0.012), 0.012, 0.018, GRIS_CLAIR, METAL)
                helice((p1[0], p1[1], z + 0.024), 0.072, GRIS_CLAIR, GRIS_CLAIR, phase=0.5 * sx * sy)
        boite((0.036, 0.03, 0.032), (0, -0.1, h0 - 0.004), GRIS_FONCE, bevel=0.01, subsurf=1)
        objectif((0, -0.117, h0 - 0.004), 0.009, METAL, prof=0.014)

    def enterprise():
        h0 = 0.26
        boite((0.2, 0.27, 0.09), (0, 0, h0), GRIS_FONCE, bevel=0.03, subsurf=1)
        boite((0.15, 0.16, 0.04), (0, 0.02, h0 + 0.06), GRIS_FONCE, bevel=0.015, subsurf=1)
        cylindre(0.03, 0.012, (0, 0.05, h0 + 0.085), BLANC, bevel=0.004)
        for sx in (-1, 1):
            tige((sx * 0.03, 0.1, h0 + 0.08), (sx * 0.05, 0.13, h0 + 0.15), 0.004, NOIR_MAT)
        for sx in (-1, 1):
            for sy in (-1, 1):
                p0 = (sx * 0.08, sy * 0.1, h0 + 0.01)
                p1 = (sx * 0.4, sy * 0.36, h0 + 0.035)
                tige(p0, p1, 0.02, CARBONE)
                boite((0.05, 0.05, 0.04), (sx * 0.11, sy * 0.125, h0 + 0.01), GRIS_FONCE, bevel=0.01)
                moteur((p1[0], p1[1], p1[2] + 0.03), 0.04, 0.05, GRIS_FONCE, METAL)
                helice((p1[0], p1[1], p1[2] + 0.06), 0.23, NOIR_MAT, GRIS_FONCE, phase=0.4 * sx * sy)
                sphere(0.008, (p1[0], p1[1], p1[2] - 0.006), LED_R if sy < 0 and sx < 0 else LED_V if sy < 0 else INDIGO)
        # train d'atterrissage
        for sx in (-1, 1):
            for sy in (-1, 1):
                tige((sx * 0.07, sy * 0.08, h0 - 0.04), (sx * 0.16, sy * 0.11, 0.012), 0.011, GRIS_FONCE)
            tige((sx * 0.16, -0.17, 0.012), (sx * 0.16, 0.17, 0.012), 0.012, GRIS_FONCE)
        # nacelle multi-capteurs sous l'avant
        boite((0.05, 0.04, 0.05), (0, -0.1, h0 - 0.07), GRIS_FONCE, bevel=0.01)
        boite((0.13, 0.1, 0.09), (0, -0.12, h0 - 0.13), GRIS_FONCE, bevel=0.02, subsurf=1)
        objectif((-0.03, -0.175, h0 - 0.115), 0.022, METAL, prof=0.02)
        objectif((0.03, -0.175, h0 - 0.115), 0.015, METAL, prof=0.02)
        objectif((0.03, -0.175, h0 - 0.155), 0.011, ORANGE, prof=0.018)
        sphere(0.007, (-0.03, -0.172, h0 - 0.158), VERRE)

    def survey():
        h0 = 0.2
        sphere(0.13, (0, 0, h0), BLANC, echelle=(1.05, 1.35, 0.5))
        boite((0.13, 0.17, 0.05), (0, 0.01, h0 - 0.045), BLANC, bevel=0.02, subsurf=1)
        for sx in (-1, 1):
            for sy in (-1, 1):
                p1 = (sx * 0.23, sy * 0.23, h0 + 0.005)
                tige((sx * 0.06, sy * 0.06, h0), p1, 0.016, BLANC)
                moteur((p1[0], p1[1], p1[2] + 0.025), 0.022, 0.035, BLANC, METAL)
                helice((p1[0], p1[1], p1[2] + 0.046), 0.13, HELICE_CLAIRE, BLANC, phase=0.7 * sx * sy)
                if sy < 0:
                    boite((0.01, 0.01, 0.012), (p1[0], p1[1] - 0.02, p1[2] - 0.012), INDIGO, bevel=0.003)
        # antenne GNSS (disque sur mât)
        tige((0, 0.02, h0 + 0.06), (0, 0.02, h0 + 0.1), 0.008, GRIS_CLAIR)
        cylindre(0.055, 0.02, (0, 0.02, h0 + 0.11), BLANC, bevel=0.008)
        cylindre(0.04, 0.004, (0, 0.02, h0 + 0.121), GRIS_FONCE)
        # train
        for sx in (-1, 1):
            for sy in (-1, 1):
                tige((sx * 0.05, sy * 0.06, h0 - 0.06), (sx * 0.13, sy * 0.08, 0.01), 0.009, BLANC)
            tige((sx * 0.13, -0.14, 0.01), (sx * 0.13, 0.14, 0.01), 0.01, GRIS_CLAIR)
        # caméra
        boite((0.05, 0.045, 0.05), (0, -0.06, h0 - 0.095), GRIS_FONCE, bevel=0.012, subsurf=1)
        objectif((0, -0.087, h0 - 0.095), 0.014, METAL)

    def cinema():
        h0 = 0.34
        boite((0.15, 0.34, 0.085), (0, 0, h0), BLANC, bevel=0.03, subsurf=1)
        boite((0.12, 0.16, 0.035), (0, 0.04, h0 + 0.055), GRIS_FONCE, bevel=0.012, subsurf=1)
        for sx in (-1, 1):
            for sy in (-1, 1):
                p0 = (sx * 0.06, sy * 0.12, h0)
                p1 = (sx * 0.36, sy * 0.22, h0 + 0.13)
                tige(p0, p1, 0.017, CARBONE)
                moteur((p1[0], p1[1], p1[2] + 0.03), 0.034, 0.045, GRIS_FONCE, METAL)
                helice((p1[0], p1[1], p1[2] + 0.058), 0.2, NOIR_MAT, GRIS_FONCE, phase=0.3 * sx * sy)
                tige(p0, (sx * 0.19, sy * 0.15, 0.012), 0.013, CARBONE)
            tige((sx * 0.19, -0.19, 0.012), (sx * 0.19, 0.19, 0.012), 0.013, CARBONE)
        # caméra cinéma sous le corps
        tige((0, -0.05, h0 - 0.04), (0, -0.05, h0 - 0.09), 0.012, METAL)
        boite((0.16, 0.03, 0.12), (0, -0.05, h0 - 0.14), GRIS_FONCE, bevel=0.008)
        boite((0.1, 0.15, 0.09), (0, -0.05, h0 - 0.15), GRIS_FONCE, bevel=0.012)
        cylindre(0.036, 0.09, (0, -0.16, h0 - 0.15), NOIR_MAT, rot=(math.radians(90), 0, 0), bevel=0.004)
        objectif((0, -0.205, h0 - 0.15), 0.03, METAL, prof=0.012)

    def agri():
        h0 = 0.42
        boite((0.28, 0.28, 0.12), (0, 0, h0), GRIS_FONCE, bevel=0.035, subsurf=1)
        boite((0.24, 0.2, 0.2), (0, 0, h0 - 0.16), CUVE, bevel=0.05, subsurf=1)
        cylindre(0.03, 0.03, (0, 0, h0 + 0.075), GRIS_CLAIR)
        for i in range(6):
            a = math.radians(30 + 60 * i)
            p0 = (math.cos(a) * 0.14, math.sin(a) * 0.14, h0 + 0.02)
            p1 = (math.cos(a) * 0.66, math.sin(a) * 0.66, h0 + 0.05)
            tige(p0, p1, 0.022, CARBONE)
            moteur((p1[0], p1[1], p1[2] + 0.035), 0.055, 0.06, GRIS_FONCE, METAL)
            helice((p1[0], p1[1], p1[2] + 0.075), 0.33, NOIR_MAT, GRIS_FONCE, phase=a + 1.2)
            tige((p1[0] * 0.92, p1[1] * 0.92, p1[2] - 0.02), (p1[0] * 0.92, p1[1] * 0.92, p1[2] - 0.12), 0.008, GRIS_CLAIR)
            cylindre(0.014, 0.025, (p1[0] * 0.92, p1[1] * 0.92, p1[2] - 0.13), ORANGE)
        for sx in (-1, 1):
            for sy in (-1, 1):
                tige((sx * 0.1, sy * 0.1, h0 - 0.06), (sx * 0.27, sy * 0.16, 0.014), 0.016, GRIS_FONCE)
            tige((sx * 0.27, -0.32, 0.014), (sx * 0.27, 0.32, 0.014), 0.017, GRIS_FONCE)

    def cargo():
        h0 = 0.44
        boite((0.24, 0.24, 0.1), (0, 0, h0), BLANC, bevel=0.03, subsurf=1)
        boite((0.16, 0.16, 0.03), (0, 0, h0 + 0.06), GRIS_FONCE, bevel=0.01)
        for sx in (-1, 1):
            for sy in (-1, 1):
                p1 = (sx * 0.4, sy * 0.4, h0 + 0.03)
                tige((sx * 0.1, sy * 0.1, h0), p1, 0.02, GRIS_FONCE)
                moteur((p1[0], p1[1], p1[2] + 0.032), 0.042, 0.05, GRIS_FONCE, METAL)
                helice((p1[0], p1[1], p1[2] + 0.065), 0.25, NOIR_MAT, GRIS_FONCE, phase=0.5 * sx * sy)
                tige((sx * 0.09, sy * 0.09, h0 - 0.04), (sx * 0.2, sy * 0.2, 0.012), 0.012, GRIS_FONCE)
                cylindre(0.02, 0.012, (sx * 0.2, sy * 0.2, 0.008), NOIR_MAT)
        # colis sous le drone, tenu par un cadre
        for sx in (-1, 1):
            tige((sx * 0.08, -0.08, h0 - 0.05), (sx * 0.08, -0.08, h0 - 0.1), 0.006, METAL)
            tige((sx * 0.08, 0.08, h0 - 0.05), (sx * 0.08, 0.08, h0 - 0.1), 0.006, METAL)
        boite((0.2, 0.2, 0.16), (0, 0, h0 - 0.19), KRAFT, bevel=0.006)
        boite((0.205, 0.04, 0.162), (0, 0, h0 - 0.19), mat("ruban", (0.75, 0.7, 0.55), rough=0.5), bevel=0.002)

    def fpv():
        h0 = 0.04
        for sx in (-1, 1):
            for sy in (-1, 1):
                p1 = (sx * 0.13, sy * 0.12, h0)
                bras_plat((sx * 0.02, sy * 0.02, h0), p1, 0.028, 0.006, CARBONE, bevel=0.003)
                moteur((p1[0], p1[1], h0 + 0.014), 0.015, 0.02, INDIGO, METAL)
                helice((p1[0], p1[1], h0 + 0.03), 0.065, HELICE_FPV, INDIGO, pales=3, phase=0.4 * sx * sy)
        boite((0.06, 0.12, 0.006), (0, 0, h0), CARBONE, bevel=0.003)
        boite((0.05, 0.1, 0.005), (0, 0, h0 + 0.036), CARBONE, bevel=0.003)
        for sx in (-1, 1):
            for sy in (-1, 1):
                tige((sx * 0.02, sy * 0.04, h0), (sx * 0.02, sy * 0.04, h0 + 0.036), 0.0035, METAL)
        boite((0.038, 0.075, 0.028), (0, 0.005, h0 + 0.055), GRIS_FONCE, bevel=0.006)
        boite((0.04, 0.012, 0.03), (0, 0.005, h0 + 0.055), mat("sangle", (0.5, 0.08, 0.06), rough=0.7), bevel=0.003)
        boite((0.022, 0.022, 0.022), (0, -0.055, h0 + 0.018), NOIR_MAT, bevel=0.004)
        objectif((0, -0.067, h0 + 0.02), 0.007, NOIR_MAT, prof=0.01)
        boite((0.03, 0.022, 0.025), (0, -0.05, h0 + 0.055), GRIS_FONCE, bevel=0.005, rot=(math.radians(-20), 0, 0))
        objectif((0, -0.064, h0 + 0.06), 0.007, METAL, prof=0.008)
        for sx in (-1, 1):
            tige((sx * 0.012, 0.05, h0 + 0.03), (sx * 0.03, 0.09, h0 + 0.07), 0.0025, NOIR_MAT)

    def cinewhoop():
        h0 = 0.045
        boite((0.07, 0.13, 0.045), (0, 0, h0 + 0.01), GRIS_FONCE, bevel=0.015, subsurf=1)
        for sx in (-1, 1):
            for sy in (-1, 1):
                c = (sx * 0.085, sy * 0.085, h0)
                bpy.ops.mesh.primitive_torus_add(major_radius=0.058, minor_radius=0.008, location=c,
                                                 major_segments=64, minor_segments=16)
                o = bpy.context.object
                o.scale = (1, 1, 2.0)
                bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
                lisse(o)
                poser(o, GRIS_FONCE)
                bras_plat((sx * 0.03, sy * 0.03, h0 - 0.008), c, 0.012, 0.006, GRIS_FONCE)
                moteur((c[0], c[1], h0 - 0.004), 0.012, 0.016, GRIS_FONCE, METAL)
                helice((c[0], c[1], h0 + 0.008), 0.05, HELICE_CLAIRE, GRIS_FONCE, pales=3, phase=0.5 * sx * sy)
        boite((0.04, 0.03, 0.034), (0, -0.075, h0 + 0.012), NOIR_MAT, bevel=0.01, subsurf=1)
        objectif((0, -0.092, h0 + 0.012), 0.01, METAL, prof=0.012)
        boite((0.05, 0.06, 0.025), (0, 0.045, h0 + 0.045), GRIS_CLAIR, bevel=0.006)

    def vtol():
        h0 = 0.25
        boite((0.12, 0.72, 0.1), (0, 0.02, h0), BLANC, bevel=0.04, subsurf=2)
        boite((0.07, 0.12, 0.04), (0, -0.2, h0 + 0.045), VERRE, bevel=0.015, subsurf=2)
        boite((1.9, 0.19, 0.022), (0, -0.02, h0 + 0.035), BLANC, bevel=0.009, subsurf=1)
        for sx in (-1, 1):
            boite((0.18, 0.15, 0.012), (sx * 0.86, 0.01, h0 + 0.04), GRIS_CLAIR, bevel=0.004)
            tige((sx * 0.32, -0.46, h0 + 0.02), (sx * 0.32, 0.66, h0 + 0.02), 0.017, GRIS_FONCE)
            for y in (-0.46, 0.46):
                moteur((sx * 0.32, y, h0 + 0.05), 0.028, 0.035, GRIS_FONCE, METAL)
                helice((sx * 0.32, y, h0 + 0.072), 0.17, NOIR_MAT, GRIS_FONCE, phase=math.pi / 2)
            boite((0.012, 0.13, 0.14), (sx * 0.32, 0.64, h0 + 0.09), BLANC, bevel=0.004)
            tige((sx * 0.32, -0.3, h0), (sx * 0.32, -0.3, 0.012), 0.008, GRIS_FONCE)
            tige((sx * 0.32, 0.45, h0), (sx * 0.32, 0.45, 0.012), 0.008, GRIS_FONCE)
        boite((0.66, 0.11, 0.014), (0, 0.66, h0 + 0.16), BLANC, bevel=0.004)
        moteur((0, 0.4, h0 + 0.005), 0.025, 0.04, GRIS_FONCE, axe="Y")
        helice((0, 0.43, h0 + 0.005), 0.14, NOIR_MAT, GRIS_FONCE, axe="Y", phase=0.3)
        boite((0.04, 0.05, 0.04), (0, -0.25, h0 - 0.06), GRIS_FONCE, bevel=0.01, subsurf=1)
        objectif((0, -0.278, h0 - 0.065), 0.01, METAL, prof=0.01)

    BATIR = {"micro": micro, "compact": lambda: compact(False), "enterprise": enterprise, "survey": survey,
             "cinema": cinema, "agri": agri, "cargo": cargo, "fpv": fpv, "cinewhoop": cinewhoop, "vtol": vtol}

    def scene_vide():
        # Pas de read_factory_settings : il effacerait aussi les matières.
        for o in list(bpy.data.objects):
            bpy.data.objects.remove(o, do_unlink=True)
        for coll in (bpy.data.meshes, bpy.data.lights, bpy.data.cameras, bpy.data.worlds):
            for b in list(coll):
                coll.remove(b)

    def studio():
        sc = bpy.context.scene
        sc.render.engine = "CYCLES"
        try:
            prefs = bpy.context.preferences.addons["cycles"].preferences
            prefs.compute_device_type = "METAL"
            prefs.get_devices()
            for d in prefs.devices:
                d.use = True
            sc.cycles.device = "GPU"
        except Exception:
            sc.cycles.device = "CPU"
        sc.cycles.samples = 96
        sc.cycles.use_denoising = True
        sc.render.film_transparent = True
        sc.render.resolution_x, sc.render.resolution_y = 1600, 1000
        sc.render.image_settings.file_format = "PNG"
        sc.render.image_settings.color_mode = "RGBA"
        try:
            sc.view_settings.view_transform = "AgX"
            sc.view_settings.look = "AgX - Medium High Contrast"
        except Exception:
            pass
        monde = bpy.data.worlds.new("monde")
        sc.world = monde
        monde.use_nodes = True
        fond = monde.node_tree.nodes["Background"]
        fond.inputs["Color"].default_value = (0.9, 0.92, 0.96, 1)
        fond.inputs["Strength"].default_value = 0.35
        bpy.ops.mesh.primitive_plane_add(size=40, location=(0, 0, 0))
        sol = bpy.context.object
        sol.is_shadow_catcher = True
        for nom, loc, energie, taille in (("cle", (-2.6, -3.2, 4.2), 260, 3.5), ("contre", (3.2, 2.5, 3.5), 160, 4.0),
                                          ("dessus", (0.3, 0.2, 5.0), 90, 5.0)):
            bpy.ops.object.light_add(type="AREA", location=loc)
            lum = bpy.context.object
            lum.data.energy = energie
            lum.data.size = taille
            d = Vector((0, 0, 0.25)) - Vector(loc)
            lum.rotation_mode = "QUATERNION"
            lum.rotation_quaternion = d.to_track_quat("-Z", "Y")

    def normaliser():
        """Ramène l'appareil à 1 unité de plus grande largeur, posé au sol."""
        objs = [o for o in bpy.context.scene.objects if o.type == "MESH" and not o.is_shadow_catcher]
        bpy.context.view_layer.update()
        mn = Vector((1e9, 1e9, 1e9))
        mx = Vector((-1e9, -1e9, -1e9))
        for o in objs:
            for c in o.bound_box:
                w = o.matrix_world @ Vector(c)
                mn = Vector((min(mn[i], w[i]) for i in range(3)))
                mx = Vector((max(mx[i], w[i]) for i in range(3)))
        k = 1.0 / max(mx.x - mn.x, mx.y - mn.y)
        bpy.ops.object.empty_add(location=(0, 0, 0))
        racine = bpy.context.object
        for o in [o for o in bpy.context.scene.objects if o.parent is None and o is not racine
                  and o.type in ("MESH", "EMPTY") and not getattr(o, "is_shadow_catcher", False)]:
            o.parent = racine
        racine.location = (-(mn.x + mx.x) / 2 * k, -(mn.y + mx.y) / 2 * k, -mn.z * k)
        racine.scale = (k, k, k)
        return (mx.z - mn.z) * k

    def camera(hauteur):
        cible = Vector((0, 0, hauteur * 0.42))
        direction = Vector((-0.62, -1.0, 0.56)).normalized()
        bpy.ops.object.camera_add(location=cible + direction * 3.6)
        cam = bpy.context.object
        cam.data.lens = 50
        cam.rotation_mode = "QUATERNION"
        cam.rotation_quaternion = (cible - cam.location).to_track_quat("-Z", "Y")
        bpy.context.scene.camera = cam

    for fam in familles:
        scene_vide()
        if bpy.context.object and bpy.context.object.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")
        BATIR[fam]()
        h = normaliser()
        studio()
        camera(h)
        bpy.context.scene.render.filepath = os.path.join(sortie, fam + ".png")
        bpy.ops.render.render(write_still=True)
        print("rendu", fam)


# --------------------------------------------------------------------------
# Partie composition (Python ordinaire + Pillow)
# --------------------------------------------------------------------------

def composer(dossier_png, dossier_webp, largeur=1280, hauteur=800):
    from PIL import Image, ImageDraw, ImageFilter
    os.makedirs(dossier_webp, exist_ok=True)
    for fam in FAMILLES:
        src = os.path.join(dossier_png, fam + ".png")
        if not os.path.exists(src):
            print("manque", src)
            continue
        im = Image.open(src).convert("RGBA")
        x0, y0, x1, y1 = im.getchannel("A").point(lambda a: 255 if a > 160 else 0).getbbox()
        mx, my = int((x1 - x0) * 0.12), int((y1 - y0) * 0.2)
        im = im.crop((max(0, x0 - mx), max(0, y0 - my), min(im.width, x1 + mx), min(im.height, y1 + my)))
        # Bords adoucis : l'ombre au sol est coupée par le recadrage ; sans ce
        # fondu, on voyait un rectangle autour de l'appareil.
        masque = Image.new("L", im.size, 0)
        bx, by = int(im.width * 0.07), int(im.height * 0.12)
        ImageDraw.Draw(masque).rectangle([bx, by, im.width - bx, im.height - by], fill=255)
        masque = masque.filter(ImageFilter.GaussianBlur(min(bx, by) * 0.8))
        alpha = Image.composite(im.getchannel("A"), Image.new("L", im.size, 0), masque)
        coeur = im.getchannel("A").point(lambda a: 255 if a > 160 else 0)
        im.putalpha(Image.composite(im.getchannel("A"), alpha, coeur))
        k = min(largeur * 0.8 / im.width, hauteur * 0.74 / im.height)
        im = im.resize((max(1, int(im.width * k)), max(1, int(im.height * k))), Image.LANCZOS)
        # fond de studio : dégradé vertical clair + halo doux au centre
        fond = Image.new("RGB", (largeur, hauteur))
        dr = ImageDraw.Draw(fond)
        haut, bas = (244, 246, 251), (224, 229, 240)
        for y in range(hauteur):
            t = y / (hauteur - 1)
            dr.line([(0, y), (largeur, y)], fill=tuple(int(haut[i] + (bas[i] - haut[i]) * t) for i in range(3)))
        halo = Image.new("L", (largeur, hauteur), 0)
        ImageDraw.Draw(halo).ellipse([largeur * 0.15, hauteur * 0.1, largeur * 0.85, hauteur * 0.95], fill=90)
        halo = halo.filter(ImageFilter.GaussianBlur(120))
        fond = Image.composite(Image.new("RGB", (largeur, hauteur), (255, 255, 255)), fond, halo)
        x = (largeur - im.width) // 2
        y = int(hauteur * 0.54 - im.height / 2)
        fond.paste(im, (x, y), im)
        dest = os.path.join(dossier_webp, fam + ".webp")
        fond.save(dest, "WEBP", quality=84, method=6)
        print(dest, os.path.getsize(dest) // 1024, "ko")


if __name__ == "__main__":
    if "--" in sys.argv:                      # lancé par Blender
        _blender_main(sys.argv[sys.argv.index("--") + 1:])
    elif len(sys.argv) >= 4 and sys.argv[1] == "composer":
        composer(sys.argv[2], sys.argv[3])
    else:
        print(__doc__)
