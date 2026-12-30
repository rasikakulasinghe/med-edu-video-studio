# Anatomical models: sources, licences and changes

Written by `tools/build_anatomy_library.py`. All models are adapted from open sources under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The credit line is drawn on every scene that uses a model; keep it if you share the pictures. Each model shows one body, not the range of normal variation. For education only, not for diagnosis or planning.

## Brain (`brain`)

- Source: [HuBMAP CCF 3D Reference Object Library](https://hubmapconsortium.github.io/ccf/pages/ccf-3d-reference-library.html), v1.2
- Body: Allen Human Reference Atlas 3D, 2020 (Allen Institute), 34-year-old female donor
- Credit: 3D model: Allen Human Reference Atlas 3D, 2020, via HuBMAP CCF, CC BY 4.0, adapted
- Citation: Ding SL, et al. Allen Human Reference Atlas - 3D, 2020. RRID:SCR_017764; Ding SL, et al. Comprehensive cellular-resolution atlas of the adult human brain. J Comp Neurol 2016;524:3127-481.
- Not in the model: Arteries, including the circle of Willis, Veins and dural sinuses, Cranial nerves other than the olfactory and optic pathway, Meninges, Pituitary gland, Internal capsule as a separate part
- Changes:
  - Structures renamed to standard anatomical names and coloured by tissue; the source colours are not used.
  - Eight neighbouring parts carry each other's names in the source (posteroventral putamen, atrium of lateral ventricle, paracingulate gyrus, rostral gyrus, frontomarginal gyrus, frontal pole, optic radiation, perirhinal gyrus). They are renamed by their position and shape.
  - In the source the hemisphere named left lies on the right side of the body; the names are exchanged here.
  - The source describes one hemisphere; the other one is nearly its mirror image, so this model shows no natural asymmetry.
  - Turned by about 3 degrees so that the median plane is exact.
  - Gyri grouped into lobes and nuclei into their parent structure.
  - Surface simplified to about a third of the triangles.

## Heart (`heart`)

- Source: [HuBMAP CCF 3D Reference Object Library](https://hubmapconsortium.github.io/ccf/pages/ccf-3d-reference-library.html), v1.2
- Body: Visible Human Project (US National Library of Medicine), female donor
- Credit: 3D model: HuBMAP CCF Reference Library (Visible Human Project), CC BY 4.0, adapted
- Citation: Browne K, et al. HuBMAP CCF 3D Reference Object Library.
- Not in the model: Chordae tendineae, Conducting system, Separate valve leaflets, Pericardium, Epicardial fat
- Changes:
  - Structures renamed to standard anatomical names and coloured by tissue; the source colours are not used.
  - Heart and thoracic vessels of the same donor joined into one model.
  - The source calls the posterior interventricular artery a branch of the circumflex artery, but its vessel joins the right coronary artery. It is named and grouped as a branch of the right coronary artery (right-dominant circulation).
  - Neck parts of the carotid, subclavian and brachiocephalic arteries left out.

## Left kidney (`kidney`)

- Source: [HuBMAP CCF 3D Reference Object Library](https://hubmapconsortium.github.io/ccf/pages/ccf-3d-reference-library.html), v1.2
- Body: Visible Human Project (US National Library of Medicine), male donor
- Credit: 3D model: HuBMAP CCF Reference Library (Visible Human Project), CC BY 4.0, adapted
- Citation: Browne K, et al. HuBMAP CCF 3D Reference Object Library.
- Not in the model: Nephron, Segmental, interlobar and arcuate vessels, Adrenal gland, Perinephric fat, The last few millimetres of the renal vein (it ends just before the kidney)
- Changes:
  - Structures renamed to standard anatomical names and coloured by tissue; the source colours are not used.
  - Kidney, urinary tract and renal vessels of the same donor joined into one model.
  - The source has the names of the right and left renal artery exchanged (the one called right lies on the left side and enters this kidney). The artery that supplies this kidney is used and named correctly.
  - Openings of the pyramids and columns closed. Ureter cut 25 mm below the kidney.
  - Shown in its place in the body; in a section it is turned upright so that the cut follows its long axis through the hilum.

## Liver and biliary tree (`liver`)

- Source: [BodyParts3D](https://dbarchive.biosciencedbc.jp/en/bodyparts3d/download.html), 4.0, part-of set
- Body: Adult male reference body (whole-body MRI, completed by medical illustrators)
- Credit: 3D model: BodyParts3D, © The Database Center for Life Science, CC BY 4.0, adapted
- Citation: Mitsuhashi N, et al. BodyParts3D: 3D structure database for anatomical concepts. Nucleic Acids Res 2009;37:D782-5.
- Not in the model: Cystic artery, Falciform and other ligaments, Major duodenal papilla, Stomach, Inferior vena cava
- Changes:
  - Structures renamed to standard anatomical names and coloured by tissue; the source colours are not used.
  - Liver, bile ducts, vessels, duodenum and pancreas of the same body joined into one model.
  - The source names the whole tube from the hepatic ducts to the duodenum "common hepatic duct". It is divided where the cystic duct joins: common hepatic duct above, common bile duct below.
  - The source has two parts called segment VIII and a segment VII that is a copy of segment VI. The part called VIII that lies behind the other one is named segment VII here, and the copy is left out.
  - The pancreatic duct pierced the far wall of the duodenum in the source; it ends at the medial wall here.
  - Segments grouped into right and left lobe; segment IV and the caudate lobe stand on their own.
  - Surface simplified.

## Lungs and bronchial tree (`lungs`)

- Source: [HuBMAP CCF 3D Reference Object Library](https://hubmapconsortium.github.io/ccf/pages/ccf-3d-reference-library.html), v1.2
- Body: Visible Human Project (US National Library of Medicine), female donor
- Credit: 3D model: HuBMAP CCF Reference Library (Visible Human Project), CC BY 4.0, adapted
- Citation: Browne K, et al. HuBMAP CCF 3D Reference Object Library.
- Not in the model: Pleura, Bronchioles and alveoli, Pulmonary vessels inside the lungs, Diaphragm
- Changes:
  - Structures renamed to standard anatomical names and coloured by tissue; the source colours are not used.
  - Segments grouped into lobes; central pulmonary vessels of the same donor added.
  - Larynx and the part of the trachea above its first ring left out.
  - Bronchi and vessels simplified; the surface of the lungs is unchanged.
