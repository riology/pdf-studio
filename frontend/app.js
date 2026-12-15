/* PDF Studio — full-featured client logic.
   All geometry is exchanged in PDF points with a top-left origin, keeping
   the canvas overlay, text layer, thumbnails, and backend in sync. */

const $ = (sel) => document.querySelector(sel);
const el = (tag, cls, html) => {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  if (html != null) n.innerHTML = html;
  return n;
};
const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
const esc = (s) => String(s ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const fmtBytes = (b) => {
  if (!b) return '0 B';
  if (b < 1024) return `${b} B`;
  if (b < 1048576) return `${(b / 1024).toFixed(1)} KB`;
  return `${(b / 1048576).toFixed(2)} MB`;
};

const S = {
  lang: (localStorage.getItem('pdfstudio_lang') === 'fr' ? 'fr' : 'en'),
  theme: localStorage.getItem('pdfstudio_theme_v2') || 'light',
  doc: null,
  docsList: [],
  page: 0,
  zoom: 1,
  viewMode: 'single', // 'single' | 'continuous'
  railTab: 'pages',
  tool: 'select',
  selectMode: 'items', // 'items' | 'text'
  shapeKind: 'rect', // 'rect' | 'ellipse' | 'line' | 'arrow'
  textMode: 'text', // 'text' | 'note'
  stampText: 'APPROVED',
  stampColor: '#d93025',
  stampImg: null,
  formMode: 'fill', // 'fill' | 'create'
  newFieldType: 'text',
  newFieldName: 'field_1',
  newFieldOptions: 'Option 1, Option 2',
  pending: [],
  selectedIdx: -1,
  order: [],
  rots: {},
  hits: [],
  activeHit: null,
  searchRegex: false,
  searchIgnoreAccents: true,
  searchQuery: '',
  txSource: 'auto',
  txTarget: 'fr',
  txEngine: 'free',
  txConfig: null,
  txBlock: null,
  txPreview: '',
  editMode: 'words', // 'words' | 'blocks' | 'find'
  words: [],
  hoverWord: null,
  activeWord: null,
  blocks: [],
  hoverBlock: null,
  activeBlock: null, // mutable copy of selected block being edited
  sig: null,
  editing: null,
  drag: null,
  cropRect: null,
  color: { highlight: '#ffe066', ink: '#d93025', shape: '#2563eb', text: '#111318', fill: '' },
  width: 2,
  opacity: 1,
  hlOpacity: 0.35,
  size: 12,
  font: 'helv',
  bold: false,
  italic: false,
  textTransform: 'none', // 'none' | 'uppercase' | 'lowercase' | 'capitalize'
  textAngle: 0,
  nativeAnnot: false,
  fields: {},
  images: {},
  pendingUpload: null, // { files, mode: 'new'|'append' } for password prompt
};

const PAGE_PALETTE = ['#ffe066', '#a7e8a0', '#9fd8ff', '#ffb3c1', '#2563eb', '#d93025', '#111318'];
const HIGHLIGHT_PALETTE = [
  { hex: '#ef4444', nameEn: 'Red', nameFr: 'Rouge' },
  { hex: '#22c55e', nameEn: 'Green', nameFr: 'Vert' },
  { hex: '#3b82f6', nameEn: 'Blue', nameFr: 'Bleu' },
  { hex: '#ffe066', nameEn: 'Yellow', nameFr: 'Jaune' },
  { hex: '#a855f7', nameEn: 'Purple', nameFr: 'Violet' },
];
const FONT_GROUPS = [
  {
    label: 'Sans-Serif',
    fonts: [
      { id: 'helv', label: 'Helvetica / Arial', css: 'Helvetica, Arial, sans-serif' },
      { id: 'calibri', label: 'Calibri', css: 'Calibri, "Segoe UI", sans-serif' },
      { id: 'segoe', label: 'Segoe UI', css: '"Segoe UI", Arial, sans-serif' },
      { id: 'candara', label: 'Candara (FR)', css: 'Candara, Calibri, sans-serif' },
      { id: 'corbel', label: 'Corbel (FR)', css: 'Corbel, Calibri, sans-serif' },
      { id: 'franklin', label: 'Franklin Gothic', css: '"Franklin Gothic Medium", Arial, sans-serif' },
      { id: 'verdana', label: 'Verdana', css: 'Verdana, Geneva, sans-serif' },
      { id: 'tahoma', label: 'Tahoma', css: 'Tahoma, Geneva, sans-serif' },
      { id: 'trebuchet', label: 'Trebuchet MS', css: '"Trebuchet MS", Helvetica, sans-serif' },
    ],
  },
  {
    label: 'Serif',
    fonts: [
      { id: 'times', label: 'Times New Roman', css: '"Times New Roman", Times, serif' },
      { id: 'palatino', label: 'Palatino Linotype (FR)', css: '"Palatino Linotype", "Book Antiqua", serif' },
      { id: 'constantia', label: 'Constantia (FR)', css: 'Constantia, Georgia, serif' },
      { id: 'georgia', label: 'Georgia', css: 'Georgia, serif' },
      { id: 'cambria', label: 'Cambria', css: 'Cambria, Georgia, serif' },
      { id: 'garamond', label: 'Garamond', css: 'Garamond, "Palatino Linotype", serif' },
    ],
  },
  {
    label: 'Monospace & Script',
    fonts: [
      { id: 'cour', label: 'Courier New', css: '"Courier New", Courier, monospace' },
      { id: 'consolas', label: 'Consolas', css: 'Consolas, "Courier New", monospace' },
      { id: 'segoepr', label: 'Segoe Print (FR)', css: '"Segoe Print", "Bradley Hand", cursive' },
    ],
  },
];
const FONT_CSS_MAP = Object.fromEntries(FONT_GROUPS.flatMap((g) => g.fonts.map((f) => [f.id, f.css])));
function cssFontFamily(id) { return FONT_CSS_MAP[id] || FONT_CSS_MAP.helv; }
function fontOptionsHtml(selected) {
  return FONT_GROUPS.map((g) => `<optgroup label="${esc(g.label)}">${g.fonts.map((f) => `<option value="${f.id}" ${selected === f.id ? 'selected' : ''}>${esc(f.label)}</option>`).join('')}</optgroup>`).join('');
}
const STAMPS = [
  { text: 'APPROVED', color: '#15803d' },
  { text: 'CONFIDENTIAL', color: '#d93025' },
  { text: 'DRAFT', color: '#6b7280' },
  { text: 'REVIEWED', color: '#2563eb' },
  { text: new Date().toISOString().slice(0, 10), color: '#111318' },
  { text: 'FINAL', color: '#7c3aed' },
];

const I18N = {
  en: {
    noDoc: 'No document',
    open: '+ Open',
    undo: 'Undo',
    redo: 'Redo',
    save: 'Save',
    download: 'Download',
    moreFeatures: 'More features',
    pages: 'Pages',
    outline: 'Outline',
    addBlank: '+ Blank',
    addFile: '+ File',
    apply: 'Apply',
    fit: 'fit',
    scroll: 'Scroll',
    single: 'Single',
    landTitle: 'Edit PDFs, word by word.',
    landSub: 'Drop PDFs or images to open — multiple files merge in order. Everything stays on your machine.',
    proofMeta: 'A4 · 595 × 842 PT · LOCAL WORKBENCH',
    pickFiles: 'Choose PDF or image files',
    landOr: 'or',
    sampleLink: 'Open sample invoice',
    dropTitle: 'Drop PDF or image files here',
    dropHint: 'PDF, PNG, JPG, WebP · up to 60 MB',
    qaMergeT: 'Merge PDFs', qaMergeS: 'Combine multiple files',
    qaImgT: 'Images to PDF', qaImgS: 'PNG, JPG or WebP',
    qaEditT: 'Word-by-Word Edit', qaEditS: 'Try on sample invoice',
    qaSignT: 'Sign & Fill Forms', qaSignS: 'AcroForm + signature',
    recentDocs: 'Recent documents',
    feats: ['Organise & Split', 'Annotate & Stamp', 'Sign & Build Forms', 'Redact & Protect', 'Compress & Export'],
    pwTitle: 'Password-protected PDF',
    pwMsg: 'Enter the password to unlock this PDF.',
    pwPh: 'PDF password',
    cancel: 'Cancel',
    unlock: 'Unlock',
    tools: {
      select: 'Select', edit: 'Edit Text', highlight: 'Highlight', text: 'Text',
      ink: 'Draw', sign: 'Sign', shape: 'Shapes', stamp: 'Stamp & Image',
      redact: 'Redact', form: 'Forms', crop: 'Crop & Resize', translate: 'Translate', tools: 'Document Tools',
    },
    tips: {
      select: 'Select/move items or copy text',
      edit: 'Detect & edit text word-by-word, by paragraph, or find & replace (Ctrl+F)',
      highlight: 'Highlight text',
      text: 'Add text or sticky note',
      ink: 'Freehand pen',
      sign: 'Draw or upload signature',
      shape: 'Box, ellipse, line, arrow',
      stamp: 'Stamps & images',
      redact: 'Permanently remove content',
      form: 'Fill or create form fields',
      crop: 'Crop or resize pages',
      translate: 'Translate paragraphs, pages, or entire PDF in place',
      tools: 'Watermark, split, compress, protect, export, OCR',
    },
    pGettingStarted: 'Getting started',
    pLoadHint: 'Load a PDF or image to begin.',
    pSelectInspect: 'Select & Inspect',
    pMoveResize: 'Items',
    pPanPage: 'Pan',
    pCopyText: 'Copy',
    pPanCardTitle: 'Pan & Move Page',
    pPanCard: 'Drag anywhere on the page to move around when zoomed in. You can also drag empty space in Items mode.',
    pDelSelected: 'Delete selected item',
    pPages: 'Pages',
    pPageSize: 'Page size',
    pFileSize: 'File size',
    pFormFields: 'Form fields',
    pVersion: 'Version',
    pPending: 'Pending edits',
    pShortcuts: 'Shortcuts',
    pEditText: 'Edit Text',
    pWords: 'Words',
    pParagraphs: 'Paragraphs',
    pFind: 'Find',
    pApplyEnter: 'Apply (Enter)',
    pDelete: 'Delete',
    pApplyEdit: 'Apply Edit',
    pHighlight: 'Highlight',
    pFreehand: 'Freehand Draw',
    pShapes: 'Shapes',
    pTextNotes: 'Text & Notes',
    pStampsImages: 'Stamps & Images',
    pSignature: 'Signature',
    pRedact: 'Redact',
    pCropResize: 'Crop & Resize',
    pDocTools: 'Document Tools',
    pWatermark: 'Watermark',
    pHeadersFooters: 'Headers, Footers & Page #',
    pSplitExtract: 'Split & Extract Pages',
    pCompress: 'Compress / Optimize',
    pProtect: 'Password Protect',
    pMetadata: 'Metadata & Privacy',
    pExport: 'Export (Images / Text / MD)',
    pOcr: 'OCR (Scanned PDF)',
    pNoOutline: 'This PDF has no outline / bookmarks.',
    pNoDocs: 'No documents yet.',
    // Full panel labels & cards
    opacity: 'Opacity', stroke: 'Stroke', thickness: 'Thickness', fillOpt: 'Fill (optional)', none: 'None',
    nativeAnnot: 'Save as native PDF annotation', nativeInk: 'Save as native PDF ink', nativeFreeText: 'Save as FreeText annotation',
    hlNoteTitle: 'How it works', hlNote: 'Drag across text to highlight. Native annotations remain editable in Adobe Acrobat and Chrome.',
    rect: 'Box', ellipse: 'Oval', line: 'Line', arrow: 'Arrow',
    textBox: 'Text box', stickyNote: 'Sticky note', font: 'Font', bold: 'Bold', italic: 'Italic', fontSize: 'Font size',
    textTransform: 'Case', rotateDeg: 'Rotate (°)', dragToMove: 'Drag box on page to reposition.',
    noteCard: 'Click anywhere on the page to drop a yellow PDF sticky note.',
    textCard: 'Click on the page to type. Press Enter to place or Shift+Enter for a new line.',
    custom: 'Custom', stampPh: 'Stamp text', orInsertImg: 'Or insert image', imgWidth: 'Image width (pt)',
    imgReady: 'Image ready — click on the page to place.', stampReady: 'Click anywhere on the page to place the stamp.',
    signHint: 'Draw your signature below, then click on the page to stamp it.',
    clearPad: 'Clear pad', useSig: 'Use signature', orUpload: 'or upload', widthPt: 'Width (pt)',
    sigReady: 'Signature ready — click on the page to place.', sigNone: 'No signature created yet.',
    redactTitle: 'Permanent Removal',
    redactWarn: 'Redaction is destructive: after saving, text and images inside the box are permanently removed from the PDF.',
    redactHow: 'Drag boxes over sensitive content, click Save, then Download.',
    pendingRedactions: 'Pending redactions',
    wordsCardTitle: 'Word-by-Word Editing',
    wordsCard: 'Click any outlined word to edit it directly. Longer words shift the rest of the line cleanly without disturbing other lines or tables.',
    detectedWords: 'Detected words on page',
    detected: 'Detected', pos: 'Pos', editWordPh: 'Edit word…', sizePt: 'Size (pt)', wordGap: 'Word gap',
    wordTip: 'Press Enter to apply. Surrounding text makes room automatically.',
    blocksCardTitle: 'Paragraph Editing',
    blocksCard: 'Click any highlighted block to inspect its font, size, color, and position, then edit with full layout control.',
    detectedBlocks: 'Detected blocks on page', detectedFont: 'Detected font',
    left: 'Left', center: 'Center', right: 'Right', justify: 'Justify',
    lineHeight: 'Line height', width: 'Width', layout: 'Layout',
    reflowPage: 'Reflow page (shift below)', autofitBox: 'Auto-fit inside box', fixedPos: 'Fixed position',
    blockTip: 'Press Ctrl+Enter to apply. Original text is cleanly removed from the PDF stream.',
    findPh: 'Find word or phrase…', regexMatch: 'Regex match', typeToSearch: 'Type to search across all pages.',
    formFields: 'Form Fields', fill: 'Fill', create: '+ Create', type: 'Type',
    textField: 'Text field', checkbox: 'Checkbox', dropdown: 'Dropdown', name: 'Name', options: 'Options', commaSep: 'Comma separated',
    formCreateCard: 'Drag a rectangle on the page to place the new field, then click Save.',
    formEmptyCard: 'No fillable fields detected on this PDF. Switch to + Create to add AcroForm fields.',
    flattenForm: 'Flatten after filling', writeForm: 'Write form values',
    cropCard: 'Drag a crop rectangle on the page, then apply to this page or all pages.',
    applyTo: 'Apply to', curPage: 'Current page', allPages: 'All pages', applyCrop: 'Apply crop',
    normPageSize: 'Normalize Page Size', size: 'Size', resizeAll: 'Resize all pages',
    angleDeg: 'Angle (°)', applyWm: 'Apply watermark',
    hdrCenter: 'Header center', ftrLeft: 'Footer left (e.g. {bates})', ftrCenter: 'Footer center', ftrRight: 'Footer right (e.g. {date})',
    applyHdrs: 'Apply headers & footers', range: 'Range', output: 'Output',
    singlePdf: 'Single merged PDF', zipPdfs: 'Individual PDFs (ZIP)', extractDl: 'Extract & download',
    quality: 'Quality', qScreen: 'Screen (smallest)', qEbook: 'Balanced (ebook)', qPrint: 'Print (high quality)', compressBtn: 'Compress PDF',
    userPwPh: 'User password (to open)', ownerPwPh: 'Owner password (optional)',
    allowPrint: 'Allow printing', allowCopy: 'Allow copying text', allowMod: 'Allow modifying', dlEnc: 'Download encrypted PDF',
    title: 'Title', author: 'Author', subject: 'Subject', keywords: 'Keywords', saveMeta: 'Save metadata', stripAll: 'Strip all',
    plainText: 'Plain Text', lang: 'Language', runOcr: 'Run OCR on all pages',
    selHint: 'Drag to move, or drag the bottom-right corner to resize.',
    turnPage: 'Turn page', removeSel: 'Delete item',
  },
  fr: {
    noDoc: 'Aucun document',
    open: '+ Ouvrir',
    undo: 'Annuler',
    redo: 'Rétablir',
    save: 'Sauver',
    download: 'Exporter',
    moreFeatures: 'Plus',
    pages: 'Pages',
    outline: 'Plan',
    addBlank: '+ Vide',
    addFile: '+ Fichier',
    apply: 'Appliquer',
    fit: 'ajuster',
    scroll: 'Défiler',
    single: 'Page',
    landTitle: 'Modifiez vos PDF, mot par mot.',
    landSub: 'Déposez des PDF ou des images pour les ouvrir — plusieurs fichiers fusionnent dans l’ordre. Tout reste en local.',
    proofMeta: 'A4 · 595 × 842 PT · ATELIER LOCAL',
    pickFiles: 'Choisir des fichiers PDF ou images',
    landOr: 'ou',
    sampleLink: 'Ouvrir la facture d’exemple',
    dropTitle: 'Déposez vos fichiers PDF ou images ici',
    dropHint: 'PDF, PNG, JPG, WebP · jusqu’à 60 Mo',
    qaMergeT: 'Fusionner des PDF', qaMergeS: 'Combiner plusieurs fichiers',
    qaImgT: 'Images vers PDF', qaImgS: 'PNG, JPG ou WebP',
    qaEditT: 'Édition mot par mot', qaEditS: 'Tester sur la facture',
    qaSignT: 'Signer & Formulaires', qaSignS: 'AcroForm + signature',
    recentDocs: 'Documents récents',
    feats: ['Organiser & Diviser', 'Annoter & Tamponner', 'Signer & Formulaires', 'Biffer & Protéger', 'Compresser & Exporter'],
    pwTitle: 'PDF protégé par mot de passe',
    pwMsg: 'Saisissez le mot de passe pour déverrouiller ce PDF.',
    pwPh: 'Mot de passe du PDF',
    cancel: 'Annuler',
    unlock: 'Déverrouiller',
    tools: {
      select: 'Sélect.', edit: 'Éditer', highlight: 'Surligner', text: 'Texte',
      ink: 'Dessin', sign: 'Signer', shape: 'Formes', stamp: 'Tampon & Image',
      redact: 'Biffer', form: 'Formulaires', crop: 'Rogner', translate: 'Traduire', tools: 'Outils PDF',
    },
    tips: {
      select: 'Sélectionner/déplacer des éléments ou copier du texte',
      edit: 'Modifier le texte mot par mot, par paragraphe ou rechercher (Ctrl+F)',
      highlight: 'Surligner du texte',
      text: 'Ajouter du texte ou une note',
      ink: 'Stylo à main levée',
      sign: 'Dessiner ou importer une signature',
      shape: 'Rectangle, ellipse, ligne, flèche',
      stamp: 'Tampons et images',
      redact: 'Supprimer définitivement du contenu',
      form: 'Remplir ou créer des champs de formulaire',
      crop: 'Rogner ou redimensionner les pages',
      translate: 'Traduire un paragraphe, une page ou tout le PDF sur place',
      tools: 'Filigrane, diviser, compresser, protéger, exporter, OCR',
    },
    pGettingStarted: 'Démarrage',
    pLoadHint: 'Chargez un PDF ou une image pour commencer.',
    pSelectInspect: 'Sélection & Infos',
    pMoveResize: 'Objets',
    pPanPage: 'Main',
    pCopyText: 'Copier',
    pPanCardTitle: 'Déplacer la page',
    pPanCard: 'Glissez n’importe où sur la page pour naviguer lorsque vous zoomez (ou glissez une zone vide en mode Objets).',
    pDelSelected: 'Supprimer la sélection',
    pPages: 'Pages',
    pPageSize: 'Taille de page',
    pFileSize: 'Taille du fichier',
    pFormFields: 'Champs',
    pVersion: 'Version',
    pPending: 'En attente',
    pShortcuts: 'Raccourcis',
    pEditText: 'Modifier le texte',
    pWords: 'Mots',
    pParagraphs: 'Blocs',
    pFind: 'Chercher',
    pApplyEnter: 'Appliquer (Entrée)',
    pDelete: 'Supprimer',
    pApplyEdit: 'Appliquer',
    pHighlight: 'Surligner',
    pFreehand: 'Dessin libre',
    pShapes: 'Formes',
    pTextNotes: 'Texte & Notes',
    pStampsImages: 'Tampons & Images',
    pSignature: 'Signature',
    pRedact: 'Biffure définitive',
    pCropResize: 'Rogner & Taille',
    pDocTools: 'Outils du document',
    pWatermark: 'Filigrane',
    pHeadersFooters: 'En-têtes, Pieds & N°',
    pSplitExtract: 'Diviser & Extraire',
    pCompress: 'Compresser / Optimiser',
    pProtect: 'Mot de passe',
    pMetadata: 'Métadonnées & Vie privée',
    pExport: 'Exporter (Images / Texte / MD)',
    pOcr: 'OCR (PDF scanné)',
    pNoOutline: 'Ce PDF ne contient aucun plan / signet.',
    pNoDocs: 'Aucun document pour le moment.',
    // Full French panel labels & cards
    opacity: 'Opacité', stroke: 'Trait', thickness: 'Épaisseur', fillOpt: 'Remplissage', none: 'Aucun',
    nativeAnnot: 'Annotation PDF native', nativeInk: 'Encre PDF native', nativeFreeText: 'Annotation FreeText native',
    hlNoteTitle: 'Astuce', hlNote: 'Glissez sur le texte pour surligner. Les annotations natives restent modifiables dans Adobe et Chrome.',
    rect: 'Cadre', ellipse: 'Ovale', line: 'Ligne', arrow: 'Flèche',
    textBox: 'Zone texte', stickyNote: 'Note', font: 'Police', bold: 'Gras', italic: 'Italique', fontSize: 'Taille',
    textTransform: 'Casse', rotateDeg: 'Rotation (°)', dragToMove: 'Glissez le cadre sur la page pour le déplacer.',
    noteCard: 'Cliquez n’importe où sur la page pour déposer une note adhésive PDF.',
    textCard: 'Cliquez sur la page pour saisir. Entrée valide, Maj+Entrée ajoute une ligne.',
    custom: 'Texte', stampPh: 'Texte du tampon', orInsertImg: 'Ou insérer une image', imgWidth: 'Largeur (pt)',
    imgReady: 'Image prête — cliquez sur la page pour la placer.', stampReady: 'Cliquez sur la page pour appliquer le tampon.',
    signHint: 'Dessinez votre signature ci-dessous, puis cliquez sur la page pour la placer.',
    clearPad: 'Effacer', useSig: 'Utiliser', orUpload: 'ou importer', widthPt: 'Largeur (pt)',
    sigReady: 'Signature prête — cliquez sur la page.', sigNone: 'Aucune signature enregistrée.',
    redactTitle: 'Suppression définitive',
    redactWarn: 'La biffure est irréversible : après enregistrement, le texte et les images sous le cadre sont effacés du fichier PDF.',
    redactHow: 'Tracez des cadres sur les zones sensibles, cliquez sur Sauver, puis Exporter.',
    pendingRedactions: 'Biffures en attente',
    wordsCardTitle: 'Édition mot par mot',
    wordsCard: 'Cliquez sur un mot encadré pour le modifier sur place. Les mots plus longs décalent la ligne sans casser le reste ni les tableaux.',
    detectedWords: 'Mots détectés sur la page',
    detected: 'Détecté', pos: 'Pos.', editWordPh: 'Modifier le mot…', sizePt: 'Taille (pt)', wordGap: 'Espace mots',
    wordTip: 'Appuyez sur Entrée pour appliquer. Le texte environnant s’adapte automatiquement.',
    blocksCardTitle: 'Édition par paragraphe',
    blocksCard: 'Cliquez sur un bloc pour inspecter sa police, taille, couleur et position, puis modifier avec contrôle complet.',
    detectedBlocks: 'Blocs détectés sur la page', detectedFont: 'Police détectée',
    left: 'Gauche', center: 'Centré', right: 'Droite', justify: 'Justifié',
    lineHeight: 'Interligne', width: 'Largeur', layout: 'Mise en page',
    reflowPage: 'Adapter la page (décaler)', autofitBox: 'Ajuster dans le cadre', fixedPos: 'Position fixe',
    blockTip: 'Appuyez sur Ctrl+Entrée pour appliquer. L’ancien texte est proprement retiré du PDF.',
    findPh: 'Rechercher un mot ou une phrase…', regexMatch: 'Expression régulière', typeToSearch: 'Saisissez pour chercher sur toutes les pages.',
    formFields: 'Champs de formulaire', fill: 'Remplir', create: '+ Créer', type: 'Type',
    textField: 'Champ texte', checkbox: 'Case à cocher', dropdown: 'Liste déroulante', name: 'Nom', options: 'Options', commaSep: 'Séparées par virgule',
    formCreateCard: 'Tracez un rectangle sur la page pour placer le champ, puis cliquez sur Sauver.',
    formEmptyCard: 'Aucun champ détecté dans ce PDF. Passez sur + Créer pour ajouter des champs AcroForm.',
    flattenForm: 'Aplatir après remplissage', writeForm: 'Enregistrer les valeurs',
    cropCard: 'Tracez un cadre de rognage sur la page, puis appliquez à cette page ou à toutes.',
    applyTo: 'Appliquer à', curPage: 'Page actuelle', allPages: 'Toutes les pages', applyCrop: 'Rogner',
    normPageSize: 'Normaliser le format', size: 'Format', resizeAll: 'Redimensionner toutes les pages',
    angleDeg: 'Angle (°)', applyWm: 'Appliquer le filigrane',
    hdrCenter: 'En-tête centré', ftrLeft: 'Pied gauche (ex. {bates})', ftrCenter: 'Pied centré', ftrRight: 'Pied droit (ex. {date})',
    applyHdrs: 'Appliquer en-têtes / pieds', range: 'Pages', output: 'Sortie',
    singlePdf: 'PDF unique fusionné', zipPdfs: 'PDF individuels (ZIP)', extractDl: 'Extraire & télécharger',
    quality: 'Qualité', qScreen: 'Écran (plus léger)', qEbook: 'Équilibré (ebook)', qPrint: 'Impression (haute qualité)', compressBtn: 'Compresser le PDF',
    userPwPh: 'Mot de passe ouverture', ownerPwPh: 'Mot de passe propriétaire (opt.)',
    allowPrint: 'Autoriser l’impression', allowCopy: 'Autoriser la copie', allowMod: 'Autoriser la modification', dlEnc: 'Télécharger le PDF chiffré',
    title: 'Titre', author: 'Auteur', subject: 'Sujet', keywords: 'Mots-clés', saveMeta: 'Enregistrer', stripAll: 'Tout effacer',
    plainText: 'Texte brut', lang: 'Langue', runOcr: 'Lancer l’OCR sur toutes les pages',
    selHint: 'Glissez pour déplacer, ou tirez le coin inférieur droit pour redimensionner.',
    turnPage: 'Changer page', removeSel: 'Supprimer',
  },
};

function tr(key) {
  return (I18N[S.lang] && I18N[S.lang][key]) || I18N.en[key] || key;
}

const PRIMARY_TOOL_IDS = ['select', 'edit', 'highlight', 'text', 'ink', 'sign'];
const MORE_TOOL_IDS = ['translate', 'shape', 'stamp', 'redact', 'form', 'crop', 'tools'];

/* ------------------------------------------------------------------ icons -- */
const ICON = {
  more: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><circle cx="5" cy="12" r="1.6" fill="currentColor" stroke="none"/><circle cx="12" cy="12" r="1.6" fill="currentColor" stroke="none"/><circle cx="19" cy="12" r="1.6" fill="currentColor" stroke="none"/></svg>',
  select: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7"><path d="M5 3l14 8-6 1.6L10.6 19z" stroke-linejoin="round"/></svg>',
  highlight: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7"><path d="M4 20h6l9-9-4-4-9 9z" stroke-linejoin="round"/><path d="M14 5l3-1 4 4-1 3" stroke-linecap="round"/></svg>',
  text: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7"><path d="M5 5h14M12 5v14M8 19h8" stroke-linecap="round"/></svg>',
  ink: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7"><path d="M3 20c3-1 4-4 6-7s4-8 9-9" stroke-linecap="round"/><circle cx="5" cy="19.5" r="1.4" fill="currentColor" stroke="none"/></svg>',
  shape: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7"><rect x="3" y="4" width="11" height="10" rx="1.5"/><circle cx="16.5" cy="15.5" r="4.5"/></svg>',
  stamp: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7"><rect x="4" y="14" width="16" height="5" rx="1.5"/><path d="M9 14v-2a3 3 0 1 1 6 0v2"/></svg>',
  sign: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7"><path d="M3 18c3.5 1 4-9 7-9s1 8 4 8 2-4 4-4 2 3 3 3" stroke-linecap="round"/><path d="M3 21h18" stroke-linecap="round" opacity=".5"/></svg>',
  redact: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7"><rect x="4" y="6" width="16" height="7" fill="currentColor" stroke="none"/><path d="M4 17h16" stroke-linecap="round" opacity=".55"/></svg>',
  edit: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7"><circle cx="10.5" cy="10.5" r="6.5"/><path d="M15.5 15.5L20 20" stroke-linecap="round"/></svg>',
  form: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7"><rect x="4" y="4" width="16" height="16" rx="2"/><path d="M8 9h8M8 13h5M8 17h3" stroke-linecap="round"/></svg>',
  crop: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7"><path d="M6 2v14a2 2 0 0 0 2 2h14M18 22V8a2 2 0 0 0-2-2H2" stroke-linecap="round"/></svg>',
  translate: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7"><path d="M4 5h10M9 3v2M5.5 5c1 4.2 3.4 7.5 6.8 9.5M12.5 5c-.9 3.6-3.2 6.8-7 9" stroke-linecap="round"/><path d="M13 20l3.5-9 3.5 9M14.2 17h4.6" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  tools: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7"><path d="M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z"/><path d="M19.4 15a1.6 1.6 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.6 1.6 0 0 0-1.8-.3 1.6 1.6 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.6 1.6 0 0 0-1-1.5 1.6 1.6 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.6 1.6 0 0 0 .3-1.8 1.6 1.6 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.6 1.6 0 0 0 1.5-1 1.6 1.6 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.6 1.6 0 0 0 1.8.3h.1a1.6 1.6 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.6 1.6 0 0 0 1 1.5 1.6 1.6 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.6 1.6 0 0 0-.3 1.8v.1a1.6 1.6 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.6 1.6 0 0 0-1.5 1z"/></svg>',
};

const TOOLS = [
  { id: 'select', label: 'Select', tip: 'Select/move items or copy text' },
  { id: 'highlight', label: 'Highlight', tip: 'Highlight text' },
  { id: 'text', label: 'Text', tip: 'Add text or sticky note' },
  { id: 'ink', label: 'Draw', tip: 'Freehand pen' },
  { id: 'shape', label: 'Shapes', tip: 'Box, ellipse, line, arrow' },
  { id: 'stamp', label: 'Stamp', tip: 'Stamps & images' },
  { id: 'sign', label: 'Sign', tip: 'Draw or upload signature' },
  { id: 'redact', label: 'Redact', tip: 'Permanently remove content' },
  { id: 'edit', label: 'Edit Text', tip: 'Detect & edit text in place, or find & replace (Ctrl+F)' },
  { id: 'form', label: 'Forms', tip: 'Fill or create form fields' },
  { id: 'crop', label: 'Crop', tip: 'Crop or resize pages' },
  { id: 'translate', label: 'Translate', tip: 'Translate paragraphs, pages, or entire PDF in place' },
  { id: 'tools', label: 'Tools', tip: 'Watermark, split, compress, protect, export, OCR' },
];

/* ------------------------------------------------------------------- api --- */
async function api(path, opts = {}) {
  const res = await fetch(path, opts);
  if (!res.ok) {
    let data = {};
    try { data = await res.json(); } catch (_) {}
    const err = new Error(data.detail || res.statusText);
    err.status = res.status;
    err.code = data.code;
    throw err;
  }
  return res.headers.get('content-type')?.includes('json') ? res.json() : res;
}

async function blobToBase64(blob) {
  return new Promise((resolve, reject) => {
    const rd = new FileReader();
    rd.onload = () => resolve(String(rd.result || '').split(',')[1] || '');
    rd.onerror = reject;
    rd.readAsDataURL(blob);
  });
}

async function downloadBlobResponse(res, fallbackName) {
  const blob = await res.blob();
  const cd = res.headers.get('content-disposition') || '';
  const m = cd.match(/filename="([^"]+)"/);
  const filename = m ? m[1] : fallbackName;
  if (window.pywebview?.api?.save_file) {
    const b64 = await blobToBase64(blob);
    const out = await window.pywebview.api.save_file(filename, b64);
    if (out?.saved) toast(`Saved: ${filename}`);
    return;
  }
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

async function downloadFromUrl(url, fallbackName) {
  if (window.pywebview?.api?.save_file) {
    busy(true);
    try {
      const res = await fetch(url);
      if (!res.ok) throw new Error(res.statusText);
      await downloadBlobResponse(res, fallbackName);
    } catch (e) { toast(e.message, 'err'); } finally { busy(false); }
    return;
  }
  window.location.href = url;
}

function toast(msg, kind) {
  const t = $('#toast');
  t.textContent = msg;
  t.className = 'show' + (kind === 'err' ? ' err' : '');
  clearTimeout(toast._t);
  toast._t = setTimeout(() => (t.className = ''), 3400);
}

function busy(on) {
  $('#pageWrap').classList.toggle('busy', on);
  document.body.style.cursor = on ? 'progress' : '';
}

/* ------------------------------------------------------------------ boot --- */
applyTheme();
buildToolbar();
bindChrome();
applyTranslations();
refreshDocsList();
const _openParam = new URLSearchParams(window.location.search).get('open');
if (_openParam) {
  loadDoc(_openParam);
  window.history.replaceState({}, '', '/');
}

function moveSlidePill(pill, target, container, instant = false) {
  if (!pill || !target || !container) return;
  const cr = container.getBoundingClientRect();
  const tr2 = target.getBoundingClientRect();
  if (tr2.width <= 0) { pill.style.opacity = '0'; return; }
  if (instant) pill.style.transition = 'none';
  pill.style.opacity = '1';
  pill.style.width = `${tr2.width}px`;
  pill.style.transform = `translateX(${tr2.left - cr.left}px)`;
  if (instant) {
    pill.offsetWidth; // force reflow
    pill.style.transition = '';
  }
}

function syncDockPill(instant = false) {
  const bar = $('#toolbar');
  const pill = $('#dockPill');
  if (!bar || !pill) return;
  const active = MORE_TOOL_IDS.includes(S.tool)
    ? $('#moreToolsBtn')
    : bar.querySelector(`.tool[data-tool="${S.tool}"]`);
  moveSlidePill(pill, active, bar, instant);
}

function syncRailPill(instant = false) {
  const tabs = $('#railTabs');
  const pill = $('#railPill');
  const active = tabs?.querySelector('.rail-tab.on');
  moveSlidePill(pill, active, tabs, instant);
}

function initSegPills() {
  document.querySelectorAll('#panel .seg').forEach((seg) => {
    let pill = seg.querySelector('.slide-pill');
    if (!pill) {
      pill = el('span', 'slide-pill');
      pill.setAttribute('aria-hidden', 'true');
      seg.insertBefore(pill, seg.firstChild);
    }
    const active = seg.querySelector('button.on');
    moveSlidePill(pill, active, seg, true);
  });
}

function applyTheme() {
  document.documentElement.dataset.theme = S.theme;
  const icon = $('#themeIcon');
  if (icon) {
    icon.innerHTML = S.theme === 'dark'
      ? '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41" stroke-linecap="round"/>'
      : '<path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/>';
  }
}

function toggleTheme() {
  S.theme = S.theme === 'dark' ? 'light' : 'dark';
  localStorage.setItem('pdfstudio_theme_v2', S.theme);
  applyTheme();
}

function getCommandItems() {
  const labels = I18N[S.lang].tools;
  const cmds = [...PRIMARY_TOOL_IDS, ...MORE_TOOL_IDS].map((id) => ({
    label: labels[id],
    tag: S.lang === 'fr' ? 'Outil' : 'Tool',
    icon: ICON[id],
    disabled: !S.doc,
    run: () => setTool(id),
  }));
  cmds.push(
    { label: S.lang === 'fr' ? 'Ouvrir des fichiers PDF / images' : 'Open PDF or image files', tag: 'File', icon: ICON.more, run: () => $('#filePicker').click() },
    { label: S.lang === 'fr' ? 'Mises à jour et nouveautés' : "Updates & What's New", tag: 'OTA', icon: ICON.more, run: openUpdateModal },
    { label: S.lang === 'fr' ? 'Changer de thème (Clair / Sombre)' : 'Toggle Dark / Light Theme', tag: 'UI', icon: ICON.more, run: toggleTheme },
    { label: S.lang === 'fr' ? 'Passer en anglais (EN)' : 'Switch to French (FR)', tag: 'Lang', icon: ICON.more, run: () => { S.lang = S.lang === 'en' ? 'fr' : 'en'; localStorage.setItem('pdfstudio_lang', S.lang); applyTranslations(); } },
    { label: tr('undo'), tag: 'Ctrl+Z', icon: ICON.more, disabled: !S.doc, run: undo },
    { label: tr('redo'), tag: 'Ctrl+Y', icon: ICON.more, disabled: !S.doc, run: redo },
    { label: tr('download'), tag: 'PDF', icon: ICON.more, disabled: !S.doc, run: () => { if (S.doc) window.location.href = `/api/docs/${S.doc.id}/download`; } },
  );
  return cmds;
}

function openCmdPalette() {
  const modal = $('#cmdModal');
  const inp = $('#cmdInput');
  modal.hidden = false;
  inp.value = '';
  inp.placeholder = S.lang === 'fr' ? 'Tapez une commande ou un outil…' : 'Type a command or tool…';
  renderCmdList('');
  requestAnimationFrame(() => inp.focus());
}

function renderCmdList(query) {
  const list = $('#cmdList');
  const q = query.trim().toLowerCase();
  const items = getCommandItems().filter((c) => !c.disabled && (!q || c.label.toLowerCase().includes(q) || c.tag.toLowerCase().includes(q)));
  if (!items.length) {
    list.innerHTML = `<div class="empty" style="padding:12px;text-align:center">${S.lang === 'fr' ? 'Aucune commande.' : 'No matching commands.'}</div>`;
    return;
  }
  list.innerHTML = '';
  items.forEach((c, idx) => {
    const b = el('button', 'cmd-item' + (idx === 0 ? ' on' : ''));
    b.innerHTML = `${c.icon}<span>${esc(c.label)}</span><span class="cmd-tag">${esc(c.tag)}</span>`;
    b.onclick = () => { $('#cmdModal').hidden = true; c.run(); };
    list.appendChild(b);
  });
}

function applyTranslations() {
  document.documentElement.lang = S.lang;
  $('#langBtn').textContent = S.lang === 'en' ? 'FR' : 'EN';
  $('#langBtn').title = S.lang === 'en' ? 'Passer en français' : 'Switch to English';
  if (!S.doc) $('#docNameBtn').textContent = `${tr('noDoc')} ▾`;
  $('#openNewBtn').textContent = tr('open');
  $('#undoBtn').title = `${tr('undo')} (Ctrl+Z)`;
  $('#undoBtn').setAttribute('aria-label', tr('undo'));
  $('#redoBtn').title = `${tr('redo')} (Ctrl+Y)`;
  $('#redoBtn').setAttribute('aria-label', tr('redo'));
  const saveCount = $('#pendingCount');
  const cntText = saveCount ? saveCount.textContent : '0';
  const cntHidden = saveCount ? saveCount.hidden : true;
  $('#saveBtn').innerHTML = `${esc(tr('save'))}<span class="count" id="pendingCount"${cntHidden ? ' hidden' : ''}>${esc(cntText)}</span>`;
  $('#downloadBtn').textContent = tr('download');

  const railTabs = document.querySelectorAll('.rail-tab');
  if (railTabs[0]) railTabs[0].textContent = tr('pages');
  if (railTabs[1]) railTabs[1].textContent = tr('outline');
  $('#addBlankBtn').textContent = tr('addBlank');
  $('#appendBtn').textContent = tr('addFile');
  $('#applyPages').textContent = tr('apply');
  $('#fit').textContent = tr('fit');
  $('#viewModeBtn').textContent = S.viewMode === 'single' ? tr('scroll') : tr('single');

  const setTxt = (id, key) => { const n = $(id); if (n) n.textContent = tr(key); };
  setTxt('#proofMeta', 'proofMeta');
  setTxt('#landTitle', 'landTitle');
  setTxt('#landSub', 'landSub');
  setTxt('#dropTitle', 'dropTitle');
  setTxt('#dropHint', 'dropHint');
  setTxt('#pickBtn', 'pickFiles');
  setTxt('#sampleBtn', 'sampleLink');
  setTxt('#qaMergeT', 'qaMergeT'); setTxt('#qaMergeS', 'qaMergeS');
  setTxt('#qaImgT', 'qaImgT'); setTxt('#qaImgS', 'qaImgS');
  setTxt('#qaEditT', 'qaEditT'); setTxt('#qaEditS', 'qaEditS');
  setTxt('#qaSignT', 'qaSignT'); setTxt('#qaSignS', 'qaSignS');

  $('#pwTitle').textContent = tr('pwTitle');
  $('#pwMsg').textContent = tr('pwMsg');
  $('#pwInput').placeholder = tr('pwPh');
  $('#pwCancel').textContent = tr('cancel');
  $('#pwSubmit').textContent = tr('unlock');

  buildToolbar();
  renderDocMenu();
  renderRecentDocs();
  renderToc();
  renderPanel();
  requestAnimationFrame(() => { syncDockPill(true); syncRailPill(true); });
}

function buildToolbar() {
  const bar = $('#toolbar');
  const labels = I18N[S.lang].tools;
  const tips = I18N[S.lang].tips;
  bar.innerHTML = '';

  const pill = el('span', 'slide-pill');
  pill.id = 'dockPill';
  pill.setAttribute('aria-hidden', 'true');
  bar.appendChild(pill);

  PRIMARY_TOOL_IDS.forEach((id) => {
    const b = el('button', 'tool' + (id === S.tool ? ' on' : ''));
    b.dataset.tool = id;
    b.title = tips[id] || '';
    b.innerHTML = `${ICON[id]}<span>${esc(labels[id])}</span>`;
    b.onclick = () => setTool(id);
    bar.appendChild(b);
  });

  // "More features" dropdown for secondary tools
  const moreActive = MORE_TOOL_IDS.includes(S.tool);
  const wrap = el('div', 'more-wrap');
  const btn = el('button', 'tool' + (moreActive ? ' on' : ''));
  btn.id = 'moreToolsBtn';
  btn.title = tr('moreFeatures');
  btn.innerHTML = `${ICON.more}<span id="moreToolsLabel">${esc(moreActive ? labels[S.tool] : tr('moreFeatures'))} ▾</span>`;

  const menu = el('div', 'more-menu');
  menu.id = 'moreToolsMenu';
  menu.hidden = true;
  MORE_TOOL_IDS.forEach((id) => {
    const item = el('button', 'more-item' + (id === S.tool ? ' on' : ''));
    item.dataset.tool = id;
    item.title = tips[id] || '';
    item.innerHTML = `${ICON[id]}<span>${esc(labels[id])}</span><span class="check">${id === S.tool ? '✓' : ''}</span>`;
    item.onclick = (e) => {
      e.stopPropagation();
      menu.hidden = true;
      setTool(id);
    };
    menu.appendChild(item);
  });

  btn.onclick = (e) => {
    e.stopPropagation();
    $('#docMenu').hidden = true;
    menu.hidden = !menu.hidden;
  };
  wrap.appendChild(btn);
  wrap.appendChild(menu);
  bar.appendChild(wrap);
  updateChrome();
  requestAnimationFrame(() => syncDockPill(true));
}

function updateChrome() {
  const has = !!S.doc;
  document.querySelectorAll('.tool, .more-item').forEach((b) => (b.disabled = !has));
  ['#prev', '#next', '#zoomIn', '#zoomOut', '#fit', '#viewModeBtn', '#addBlankBtn', '#appendBtn'].forEach((sel) => {
    const n = document.querySelector(sel);
    if (n) n.disabled = !has;
  });
}

function setTool(id) {
  S.tool = id;
  if (id !== 'select' && id !== 'text') S.selectedIdx = -1;
  if (id !== 'crop') S.cropRect = null;
  if (id !== 'edit') { S.activeBlock = null; S.hoverBlock = null; S.activeWord = null; S.hoverWord = null; }
  if (id !== 'translate') { S.txBlock = null; S.txPreview = ''; }

  // Switching to an editing tool while in Scroll mode returns to Single page view so canvas editing works
  if (S.viewMode === 'continuous' && S.doc && id !== 'select') {
    S.viewMode = 'single';
    $('#viewModeBtn').textContent = tr('scroll');
    $('#viewModeBtn').classList.remove('on');
    renderCurrentView();
  }

  // Update active classes in-place so the Prism-Warp pill slides smoothly!
  const labels = I18N[S.lang].tools;
  const moreActive = MORE_TOOL_IDS.includes(id);
  document.querySelectorAll('#toolbar .tool[data-tool]').forEach((b) => {
    b.classList.toggle('on', b.dataset.tool === id);
  });
  const mBtn = $('#moreToolsBtn');
  if (mBtn) {
    mBtn.classList.toggle('on', moreActive);
    const lbl = $('#moreToolsLabel');
    if (lbl) lbl.textContent = `${moreActive ? labels[id] : tr('moreFeatures')} ▾`;
  }
  document.querySelectorAll('#moreToolsMenu .more-item').forEach((it) => {
    const on = it.dataset.tool === id;
    it.classList.toggle('on', on);
    const chk = it.querySelector('.check');
    if (chk) chk.textContent = on ? '✓' : '';
  });
  requestAnimationFrame(() => syncDockPill(false));

  const cur = {
    select: S.selectMode === 'pan' ? 'grab' : (S.selectMode === 'text' ? 'text' : 'grab'),
    text: 'text',
    edit: S.editMode !== 'find' ? 'text' : 'default',
    translate: 'pointer',
    form: S.formMode === 'create' ? 'crosshair' : 'pointer',
    tools: 'default',
  }[id] || 'crosshair';
  $('#overlay').style.cursor = cur;
  updateTextLayerMode();
  closeTextEditor();
  if (id === 'edit' && S.doc) {
    if (S.editMode === 'words') loadPageWords(S.page);
    else if (S.editMode === 'blocks') loadPageBlocks(S.page);
  }
  if (id === 'translate' && S.doc) {
    loadPageBlocks(S.page);
    loadTranslateConfig();
  }
  renderPanel();
  drawOverlay();
}

function updateTextLayerMode() {
  const tl = $('#textLayer');
  const active = S.tool === 'select' && S.selectMode === 'text' && S.viewMode === 'single';
  tl.classList.toggle('active', active);
}

function bindChrome() {
  $('#prev').onclick = () => showPage(S.page - 1);
  $('#next').onclick = () => showPage(S.page + 1);
  $('#zoomIn').onclick = () => { S.zoom = clamp(S.zoom * 1.25, 0.25, 6); updateZoomLabel(); renderCurrentView(); };
  $('#zoomOut').onclick = () => { S.zoom = clamp(S.zoom / 1.25, 0.25, 6); updateZoomLabel(); renderCurrentView(); };
  $('#fit').onclick = () => { S.zoom = 1; updateZoomLabel(); renderCurrentView(); };
  $('#scroll').addEventListener('wheel', (e) => {
    if (!S.doc || !(e.ctrlKey || e.metaKey)) return;
    e.preventDefault();
    S.zoom = clamp(S.zoom * (e.deltaY < 0 ? 1.15 : 1 / 1.15), 0.25, 6);
    updateZoomLabel();
    renderCurrentView();
  }, { passive: false });
  $('#viewModeBtn').onclick = () => {
    S.viewMode = S.viewMode === 'single' ? 'continuous' : 'single';
    $('#viewModeBtn').textContent = S.viewMode === 'single' ? tr('scroll') : tr('single');
    $('#viewModeBtn').classList.toggle('on', S.viewMode === 'continuous');
    renderCurrentView();
  };

  $('#langBtn').onclick = () => {
    S.lang = S.lang === 'en' ? 'fr' : 'en';
    localStorage.setItem('pdfstudio_lang', S.lang);
    applyTranslations();
  };
  $('#themeBtn').onclick = toggleTheme;
  $('#cmdBtn').onclick = openCmdPalette;
  $('#cmdModal').onclick = (e) => { if (e.target.id === 'cmdModal') $('#cmdModal').hidden = true; };
  $('#cmdInput').oninput = (e) => renderCmdList(e.target.value);
  $('#cmdInput').onkeydown = (e) => {
    if (e.key === 'Escape') { $('#cmdModal').hidden = true; return; }
    const items = [...$('#cmdList').querySelectorAll('.cmd-item')];
    if (!items.length) return;
    let cur = items.findIndex((x) => x.classList.contains('on'));
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      items.forEach((x) => x.classList.remove('on'));
      items[(cur + 1) % items.length].classList.add('on');
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      items.forEach((x) => x.classList.remove('on'));
      items[(cur - 1 + items.length) % items.length].classList.add('on');
    } else if (e.key === 'Enter') {
      e.preventDefault();
      (items[cur >= 0 ? cur : 0])?.click();
    }
  };

  $('#saveBtn').onclick = savePending;
  $('#undoBtn').onclick = undo;
  $('#redoBtn').onclick = redo;
  $('#downloadBtn').onclick = () => {
    if (!S.doc) return;
    downloadFromUrl(`/api/docs/${S.doc.id}/download`, `${S.doc.name.replace(/\.pdf$/i, '')}-edited.pdf`);
  };
  $('#applyPages').onclick = applyPages;
  $('#addBlankBtn').onclick = addBlankPage;
  $('#appendBtn').onclick = () => $('#appendPicker').click();
  $('#openNewBtn').onclick = () => $('#filePicker').click();

  // Home logo button
  $('#homeBtn').onclick = () => {
    const land = $('#landing');
    if (S.doc) {
      land.classList.toggle('hide');
      if (!land.classList.contains('hide')) refreshDocsList();
    } else {
      land.classList.remove('hide');
    }
  };

  // Document switcher menu
  $('#docNameBtn').onclick = (e) => {
    e.stopPropagation();
    const menu = $('#docMenu');
    menu.hidden = !menu.hidden;
    if (!menu.hidden) refreshDocsList();
  };
  document.addEventListener('click', () => {
    $('#docMenu').hidden = true;
    const mm = $('#moreToolsMenu');
    if (mm) mm.hidden = true;
  });

  // Left rail tabs
  document.querySelectorAll('.rail-tab').forEach((btn) => {
    btn.onclick = () => {
      S.railTab = btn.dataset.rail;
      document.querySelectorAll('.rail-tab').forEach((b) => b.classList.toggle('on', b.dataset.rail === S.railTab));
      syncRailPill(false);
      $('#railPages').hidden = S.railTab !== 'pages';
      $('#railToc').hidden = S.railTab !== 'toc';
      if (S.railTab === 'toc') renderToc();
    };
  });

  // Upload & Home quick actions
  async function openSampleInvoice(startTool = null) {
    try {
      const res = await fetch('/samples/demo-invoice.pdf');
      if (!res.ok) throw new Error('sample not available');
      const blob = await res.blob();
      await upload([new File([blob], 'demo-invoice.pdf', { type: 'application/pdf' })]);
      if (startTool) setTool(startTool);
    } catch (err) { toast(err.message, 'err'); }
  }
  $('#pickBtn').onclick = () => $('#filePicker').click();
  const sBtn = $('#sampleBtn');
  if (sBtn) sBtn.onclick = () => openSampleInvoice();
  const qaMerge = $('#qaMerge');
  if (qaMerge) qaMerge.onclick = () => $('#filePicker').click();
  const qaImg = $('#qaImg');
  if (qaImg) qaImg.onclick = () => $('#imgOnlyPicker').click();
  const qaEdit = $('#qaSampleEdit');
  if (qaEdit) qaEdit.onclick = () => openSampleInvoice('edit');
  const qaSign = $('#qaSampleSign');
  if (qaSign) qaSign.onclick = () => openSampleInvoice('sign');

  $('#filePicker').onchange = (e) => {
    const files = [...e.target.files];
    e.target.value = '';
    if (files.length) upload(files);
  };
  const iop = $('#imgOnlyPicker');
  if (iop) iop.onchange = (e) => {
    const files = [...e.target.files];
    e.target.value = '';
    if (files.length) upload(files);
  };
  $('#appendPicker').onchange = (e) => {
    const files = [...e.target.files];
    e.target.value = '';
    if (files.length) appendFiles(files);
  };

  const dz = $('#drop');
  ['dragenter', 'dragover'].forEach((ev) => dz.addEventListener(ev, (e) => {
    e.preventDefault(); dz.classList.add('over');
  }));
  ['dragleave', 'drop'].forEach((ev) => dz.addEventListener(ev, (e) => {
    e.preventDefault(); dz.classList.remove('over');
  }));
  dz.addEventListener('drop', (e) => {
    const files = [...(e.dataTransfer?.files || [])];
    if (files.length) upload(files);
    else toast('Please drop PDF or image files', 'err');
  });

  // Password modal
  $('#pwCancel').onclick = () => { $('#pwModal').hidden = true; S.pendingUpload = null; };
  $('#pwSubmit').onclick = submitPasswordModal;
  $('#pwInput').onkeydown = (e) => { if (e.key === 'Enter') submitPasswordModal(); };

  window.addEventListener('resize', () => {
    syncDockPill(true);
    syncRailPill(true);
    if (S.doc && S.viewMode === 'single') showPage(S.page, { force: true });
  });
  window.addEventListener('keydown', (e) => {
    const inInput = /INPUT|TEXTAREA|SELECT/.test(document.activeElement?.tagName || '');
    if (e.key === 'Escape') {
      closeTextEditor();
      S.drag = null;
      S.activeHit = null;
      S.selectedIdx = -1;
      S.cropRect = null;
      $('#pwModal').hidden = true;
      $('#cmdModal').hidden = true;
      drawOverlay();
      return;
    }
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
      e.preventDefault();
      if ($('#cmdModal').hidden) openCmdPalette();
      else $('#cmdModal').hidden = true;
      return;
    }
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') {
      e.preventDefault();
      if (S.pending.length) savePending();
      return;
    }
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'f') {
      if (S.doc) { e.preventDefault(); S.editMode = 'find'; setTool('edit'); }
      return;
    }
    if (inInput) return;
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'z' && !e.shiftKey) {
      e.preventDefault(); undo(); return;
    }
    if ((e.ctrlKey || e.metaKey) && (e.key.toLowerCase() === 'y' || (e.key.toLowerCase() === 'z' && e.shiftKey))) {
      e.preventDefault(); redo(); return;
    }
    if ((e.key === 'Delete' || e.key === 'Backspace') && S.selectedIdx >= 0 && S.selectedIdx < S.pending.length) {
      e.preventDefault();
      S.pending.splice(S.selectedIdx, 1);
      S.selectedIdx = -1;
      markDirty();
      drawOverlay();
      renderPanel();
      toast('Removed selected item');
      return;
    }
    if (e.key === 'ArrowLeft' && S.doc && S.viewMode === 'single') showPage(S.page - 1);
    if (e.key === 'ArrowRight' && S.doc && S.viewMode === 'single') showPage(S.page + 1);
  });
}

/* ----------------------------------------------------------- docs & upload -- */
async function refreshDocsList() {
  try {
    const res = await api('/api/docs');
    S.docsList = res.docs || [];
    renderDocMenu();
    renderRecentDocs();
  } catch (_) {}
}

function renderDocMenu() {
  const menu = $('#docMenu');
  if (!menu) return;
  if (!S.docsList.length) {
    menu.innerHTML = `<div class="empty" style="padding:8px">${esc(tr('pNoDocs'))}</div>`;
    return;
  }
  menu.innerHTML = S.docsList.map((d) => `
    <div class="doc-menu-item${S.doc?.id === d.id ? ' on' : ''}" data-id="${esc(d.id)}">
      <span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;flex:1">${esc(d.name)}</span>
      <span class="meta">${d.pages}p</span>
      <button class="del" data-del="${esc(d.id)}" title="Delete document">✕</button>
    </div>`).join('');
  menu.querySelectorAll('.doc-menu-item').forEach((row) => {
    row.onclick = (e) => {
      if (e.target.dataset.del) return;
      loadDoc(row.dataset.id);
      menu.hidden = true;
    };
  });
  menu.querySelectorAll('[data-del]').forEach((btn) => {
    btn.onclick = async (e) => {
      e.stopPropagation();
      const id = btn.dataset.del;
      try {
        await api(`/api/docs/${id}`, { method: 'DELETE' });
        if (S.doc?.id === id) {
          S.doc = null;
          $('#landing').classList.remove('hide');
          $('#docNameBtn').textContent = 'No document ▾';
          updateChrome();
        }
        refreshDocsList();
        toast('Document deleted');
      } catch (err) { toast(err.message, 'err'); }
    };
  });
}

function renderRecentDocs() {
  const box = $('#recentDocs');
  if (!box) return;
  if (!S.docsList.length) { box.hidden = true; return; }
  box.hidden = false;
  box.innerHTML = `<h4>${esc(tr('recentDocs'))}</h4><div class="recent-list">` +
    S.docsList.slice(0, 5).map((d) => `
      <button class="recent-item" data-id="${esc(d.id)}">
        <span>${esc(d.name)}</span>
        <span style="color:#6b7280;font-size:11.5px">${d.pages}p · ${fmtBytes(d.sizeBytes)}</span>
      </button>`).join('') + `</div>`;
  box.querySelectorAll('.recent-item').forEach((b) => {
    b.onclick = () => loadDoc(b.dataset.id);
  });
}

async function loadDoc(docId) {
  busy(true);
  try {
    const info = await api(`/api/docs/${docId}`);
    adopt(info, { fresh: true });
    $('#landing').classList.add('hide');
    toast(`Opened ${info.name}`);
  } catch (e) { toast(e.message, 'err'); } finally { busy(false); }
}

function openPasswordModal(files, mode, message) {
  S.pendingUpload = { files, mode };
  $('#pwMsg').textContent = message || 'Enter the password to unlock this PDF.';
  $('#pwInput').value = '';
  $('#pwModal').hidden = false;
  $('#pwInput').focus();
}

function submitPasswordModal() {
  if (!S.pendingUpload) return;
  const pw = $('#pwInput').value;
  const { files, mode } = S.pendingUpload;
  $('#pwModal').hidden = true;
  S.pendingUpload = null;
  if (mode === 'append') appendFiles(files, pw);
  else upload(files, pw);
}

async function upload(files, password = null) {
  if (!files.length) return;
  busy(true);
  try {
    const fd = new FormData();
    files.forEach((f) => fd.append('files', f));
    if (password) fd.append('password', password);
    const info = await api('/api/docs', { method: 'POST', body: fd });
    adopt(info, { fresh: true });
    $('#landing').classList.add('hide');
    refreshDocsList();
    toast(files.length > 1 ? `Merged ${files.length} files` : 'Document loaded');
  } catch (e) {
    if (e.code === 'PASSWORD_REQUIRED' || e.code === 'INVALID_PASSWORD') {
      openPasswordModal(files, 'new', e.message);
    } else {
      toast(e.message, 'err');
    }
  } finally { busy(false); }
}

async function appendFiles(files, password = null) {
  if (!S.doc || !files.length) return;
  busy(true);
  try {
    const fd = new FormData();
    files.forEach((f) => fd.append('files', f));
    if (password) fd.append('password', password);
    const info = await api(`/api/docs/${S.doc.id}/append`, { method: 'POST', body: fd });
    adopt(info);
    toast(`Appended ${files.length} file${files.length > 1 ? 's' : ''}`);
  } catch (e) {
    if (e.code === 'PASSWORD_REQUIRED' || e.code === 'INVALID_PASSWORD') {
      openPasswordModal(files, 'append', e.message);
    } else {
      toast(e.message, 'err');
    }
  } finally { busy(false); }
}

function adopt(info, { fresh = false } = {}) {
  S.doc = info;
  S.page = fresh ? 0 : clamp(S.page, 0, Math.max(0, info.pages.length - 1));
  if (fresh) { S.pending = []; S.hits = []; S.activeHit = null; S.selectedIdx = -1; S.cropRect = null; S.blocks = []; S.activeBlock = null; S.words = []; S.activeWord = null; }
  S.order = [...Array(info.pages.length).keys()];
  S.rots = {};
  S.fields = {};
  info.fields.forEach((f) => {
    S.fields[f.name] = f.type === 'CheckBox' ? (f.value === 'Yes' || f.value === true || f.value === 'On') : (f.value ?? '');
  });
  $('#docNameBtn').textContent = `${info.name} · ${info.pages.length}p ▾`;
  $('#downloadBtn').disabled = false;
  $('#undoBtn').disabled = !info.canUndo && !S.pending.length;
  $('#redoBtn').disabled = !info.canRedo;
  updateChrome();
  markDirty();
  renderThumbs();
  renderToc();
  renderCurrentView();
  renderPanel();
}

function markDirty() {
  const n = S.pending.length;
  $('#saveBtn').disabled = n === 0;
  $('#undoBtn').disabled = !S.doc?.canUndo && n === 0;
  const c = $('#pendingCount');
  c.hidden = n === 0;
  c.textContent = n;
}

/* ------------------------------------------------------------ page render -- */
function updateZoomLabel() {
  const btn = $('#fit');
  if (!btn) return;
  btn.textContent = Math.abs(S.zoom - 1) < 0.02 ? tr('fit') : `${Math.round(S.zoom * 100)}%`;
}

function renderCurrentView() {
  if (!S.doc) return;
  updateZoomLabel();
  if (S.viewMode === 'continuous') {
    $('#pageWrap').hidden = true;
    $('#continuousWrap').hidden = false;
    closeTextEditor();
    renderContinuous();
  } else {
    $('#continuousWrap').hidden = true;
    $('#pageWrap').hidden = false;
    showPage(S.page, { force: true });
  }
  updateTextLayerMode();
}

function renderContinuous() {
  const wrap = $('#continuousWrap');
  const scroll = $('#scroll');
  const availW = Math.max(240, scroll.clientWidth - 64);
  wrap.innerHTML = '';
  $('#pageLabel').textContent = `${S.doc.pages.length} pages`;
  S.doc.pages.forEach((meta, i) => {
    const disp = clamp((availW / meta.width) * S.zoom * 0.85, 0.25, 5.0);
    const render = clamp(disp * 1.8, 0.6, 3.6);
    const box = el('div', 'cont-page');
    box.style.width = `${(meta.width * disp).toFixed(1)}px`;
    box.innerHTML = `<img loading="lazy" src="/api/docs/${S.doc.id}/pages/${i}.png?s=${render.toFixed(2)}&v=${S.doc.version}" alt="Page ${i + 1}" />
      <span class="cont-badge">${i + 1} / ${S.doc.pages.length}</span>`;
    box.onclick = () => {
      S.page = i;
      S.viewMode = 'single';
      $('#viewModeBtn').textContent = tr('scroll');
      $('#viewModeBtn').classList.remove('on');
      renderCurrentView();
    };
    wrap.appendChild(box);
  });
}

function showPage(i, { force = false } = {}) {
  if (!S.doc) return;
  i = clamp(i, 0, S.doc.pages.length - 1);
  if (i === S.page && !force && $('#pageImg').src) { drawOverlay(); return; }
  S.page = i;
  const meta = S.doc.pages[i];
  const scroll = $('#scroll');
  const availW = Math.max(240, scroll.clientWidth - 56);
  const availH = Math.max(240, scroll.clientHeight - 56);
  const display = clamp(Math.min(availW / meta.width, availH / meta.height) * S.zoom, 0.25, 6.0);
  const render = clamp(display * 2, 0.6, 4.0);

  const img = $('#pageImg');
  const wrap = $('#pageWrap');
  wrap.hidden = false;
  $('#pageLabel').textContent = `${i + 1} / ${S.doc.pages.length}`;
  wrap.style.width = `${(meta.width * display).toFixed(1)}px`;
  img.style.width = '100%';
  img.style.height = 'auto';

  const onReady = () => {
    const c = $('#overlay');
    if (img.naturalWidth) {
      c.width = img.naturalWidth;
      c.height = img.naturalHeight;
    }
    closeTextEditor();
    drawOverlay();
    loadTextLayer(i, display);
    updateTextLayerMode();
    if (S.tool === 'edit') {
      if (S.editMode === 'words') loadPageWords(i);
      else if (S.editMode === 'blocks') loadPageBlocks(i);
    } else if (S.tool === 'translate') {
      S.txBlock = null;
      S.txPreview = '';
      loadPageBlocks(i);
    }
  };

  const url = `/api/docs/${S.doc.id}/pages/${i}.png?s=${render.toFixed(3)}&v=${S.doc.version}`;
  if (img.getAttribute('src') === url && img.complete && img.naturalWidth > 0) {
    onReady();
  } else {
    img.onload = onReady;
    img.src = url;
  }
  renderThumbs();
}

async function loadTextLayer(pageIdx, displayScale) {
  const tl = $('#textLayer');
  tl.innerHTML = '';
  if (!S.doc) return;
  try {
    const res = await api(`/api/docs/${S.doc.id}/pages/${pageIdx}/text`);
    if (pageIdx !== S.page) return;
    const frag = document.createDocumentFragment();
    (res.spans || []).forEach((sp) => {
      const [x0, y0, x1, y1] = sp.rect;
      const node = document.createElement('span');
      node.textContent = sp.text;
      node.style.left = `${x0 * displayScale}px`;
      node.style.top = `${y0 * displayScale}px`;
      node.style.fontSize = `${Math.max(6, (y1 - y0) * displayScale * 0.88)}px`;
      node.style.width = `${Math.max(4, (x1 - x0) * displayScale)}px`;
      frag.appendChild(node);
    });
    tl.appendChild(frag);
    updateTextLayerMode();
  } catch (_) {}
}

/* ---------------------------------------------------------------- overlay -- */
function itemBounds(it) {
  if (it.rect) return [...it.rect];
  if (it.rects && it.rects.length) {
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    it.rects.forEach(([a, b, c, d]) => {
      x0 = Math.min(x0, a); y0 = Math.min(y0, b); x1 = Math.max(x1, c); y1 = Math.max(y1, d);
    });
    return [x0, y0, x1, y1];
  }
  if (it.points && it.points.length) {
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    it.points.forEach(([x, y]) => {
      x0 = Math.min(x0, x); y0 = Math.min(y0, y); x1 = Math.max(x1, x); y1 = Math.max(y1, y);
    });
    return [x0 - 4, y0 - 4, x1 + 4, y1 + 4];
  }
  return null;
}

function drawOverlay() {
  const c = $('#overlay');
  if (!c || !S.doc) return;
  const ctx = c.getContext('2d');
  ctx.clearRect(0, 0, c.width, c.height);
  const meta = S.doc.pages[S.page];
  if (!meta) return;
  const f = c.width / meta.width;

  // Form field outlines
  if (S.tool === 'form') {
    S.doc.fields.filter((x) => x.page === S.page).forEach((fd) => {
      const [x0, y0, x1, y1] = fd.rect;
      ctx.save();
      ctx.setLineDash([4, 3]);
      ctx.strokeStyle = 'rgba(37,99,235,.85)';
      ctx.fillStyle = 'rgba(37,99,235,.06)';
      ctx.lineWidth = 1.2;
      ctx.fillRect(x0 * f, y0 * f, (x1 - x0) * f, (y1 - y0) * f);
      ctx.strokeRect(x0 * f, y0 * f, (x1 - x0) * f, (y1 - y0) * f);
      ctx.restore();
    });
  }

  // Detected editable words (word-by-word mode)
  if (S.tool === 'edit' && S.editMode === 'words') {
    S.words.filter((w) => w.page === S.page).forEach((w) => {
      const isAct = S.activeWord && S.activeWord.id === w.id;
      const isHov = S.hoverWord && S.hoverWord.id === w.id;
      const [x0, y0, x1, y1] = w.rect;
      ctx.save();
      ctx.strokeStyle = isAct ? '#2563eb' : (isHov ? 'rgba(37,99,235,.9)' : 'rgba(37,99,235,.22)');
      ctx.fillStyle = isAct ? 'rgba(37,99,235,.12)' : (isHov ? 'rgba(37,99,235,.14)' : 'transparent');
      ctx.lineWidth = isAct || isHov ? 1.5 : 0.8;
      ctx.fillRect(x0 * f - 1, y0 * f - 1, (x1 - x0) * f + 2, (y1 - y0) * f + 2);
      ctx.strokeRect(x0 * f - 1, y0 * f - 1, (x1 - x0) * f + 2, (y1 - y0) * f + 2);
      ctx.restore();
    });
  }

  // Detected editable text blocks (Edit Paragraphs & Translate tools)
  if ((S.tool === 'edit' && S.editMode === 'blocks') || S.tool === 'translate') {
    S.blocks.filter((b) => b.page === S.page).forEach((b) => {
      const isAct = (S.tool === 'translate' ? S.txBlock?.id : S.activeBlock?.id) === b.id;
      const isHov = S.hoverBlock && S.hoverBlock.id === b.id;
      const [x0, y0, x1, y1] = (S.tool === 'edit' && isAct) ? S.activeBlock.rect : b.rect;
      ctx.save();
      ctx.strokeStyle = isAct ? '#0077b6' : (isHov ? 'rgba(0,119,182,.85)' : 'rgba(0,119,182,.30)');
      ctx.fillStyle = isAct ? 'rgba(0,180,216,.12)' : (isHov ? 'rgba(0,180,216,.08)' : 'transparent');
      ctx.lineWidth = isAct ? 1.8 : 1;
      ctx.setLineDash(isAct ? [] : [4, 3]);
      ctx.fillRect(x0 * f - 1, y0 * f - 1, (x1 - x0) * f + 2, (y1 - y0) * f + 2);
      ctx.strokeRect(x0 * f - 1, y0 * f - 1, (x1 - x0) * f + 2, (y1 - y0) * f + 2);
      ctx.restore();
    });
  }

  // Search hits
  S.hits.filter((h) => h.page === S.page).forEach((h) => {
    const active = S.activeHit === h;
    const [x0, y0, x1, y1] = h.rect;
    ctx.fillStyle = active ? 'rgba(37,99,235,.22)' : 'rgba(255,214,0,.28)';
    ctx.fillRect(x0 * f, y0 * f, (x1 - x0) * f, (y1 - y0) * f);
    ctx.strokeStyle = active ? '#2563eb' : 'rgba(37,99,235,.45)';
    ctx.lineWidth = active ? 1.8 : 1;
    ctx.strokeRect(x0 * f, y0 * f, (x1 - x0) * f, (y1 - y0) * f);
  });

  // Pending items
  S.pending.forEach((it, idx) => {
    if (it.page !== S.page) return;
    drawItem(ctx, it, f);
    if (idx === S.selectedIdx) {
      const b = itemBounds(it);
      if (b) {
        const [x0, y0, x1, y1] = b;
        ctx.save();
        ctx.strokeStyle = '#2563eb';
        ctx.lineWidth = 1.6;
        ctx.setLineDash([5, 4]);
        ctx.strokeRect(x0 * f - 2, y0 * f - 2, (x1 - x0) * f + 4, (y1 - y0) * f + 4);
        ctx.setLineDash([]);
        // Bottom-right resize handle (for rect-based items)
        if (it.rect) {
          ctx.fillStyle = '#2563eb';
          ctx.fillRect(x1 * f - 4, y1 * f - 4, 10, 10);
        }
        ctx.restore();
      }
    }
  });

  // Crop overlay
  if (S.tool === 'crop' && S.cropRect) {
    const [x0, y0, x1, y1] = S.cropRect;
    ctx.save();
    ctx.fillStyle = 'rgba(17,19,24,.38)';
    ctx.fillRect(0, 0, c.width, y0 * f);
    ctx.fillRect(0, y1 * f, c.width, c.height - y1 * f);
    ctx.fillRect(0, y0 * f, x0 * f, (y1 - y0) * f);
    ctx.fillRect(x1 * f, y0 * f, c.width - x1 * f, (y1 - y0) * f);
    ctx.strokeStyle = '#2563eb';
    ctx.lineWidth = 2;
    ctx.setLineDash([6, 4]);
    ctx.strokeRect(x0 * f, y0 * f, (x1 - x0) * f, (y1 - y0) * f);
    ctx.restore();
  }

  if (S.drag && !S.drag.mode) drawItem(ctx, dragToItem(S.drag), f);
}

function drawItem(ctx, it, f) {
  if (!it) return;
  ctx.save();
  const op = it.opacity ?? 1;
  ctx.globalAlpha = op;
  const lw = Math.max(1, (it.width || 2) * f);
  switch (it.type) {
    case 'highlight': {
      const [x0, y0, x1, y1] = it.rect;
      ctx.globalAlpha = it.opacity ?? 0.32;
      ctx.fillStyle = it.color || S.color.highlight;
      ctx.fillRect(x0 * f, y0 * f, (x1 - x0) * f, (y1 - y0) * f);
      break;
    }
    case 'rect': {
      const [x0, y0, x1, y1] = it.rect;
      if (it.fill) {
        ctx.fillStyle = hexA(it.fill, 0.35);
        ctx.fillRect(x0 * f, y0 * f, (x1 - x0) * f, (y1 - y0) * f);
      }
      ctx.strokeStyle = it.color;
      ctx.lineWidth = lw;
      ctx.strokeRect(x0 * f, y0 * f, (x1 - x0) * f, (y1 - y0) * f);
      break;
    }
    case 'ellipse': {
      const [x0, y0, x1, y1] = it.rect;
      ctx.beginPath();
      ctx.ellipse((x0 + x1) / 2 * f, (y0 + y1) / 2 * f, Math.abs(x1 - x0) / 2 * f, Math.abs(y1 - y0) / 2 * f, 0, 0, Math.PI * 2);
      if (it.fill) { ctx.fillStyle = hexA(it.fill, 0.35); ctx.fill(); }
      ctx.strokeStyle = it.color;
      ctx.lineWidth = lw;
      ctx.stroke();
      break;
    }
    case 'line': {
      const [[x0, y0], [x1, y1]] = it.points;
      ctx.strokeStyle = it.color;
      ctx.lineWidth = lw;
      ctx.beginPath();
      ctx.moveTo(x0 * f, y0 * f);
      ctx.lineTo(x1 * f, y1 * f);
      ctx.stroke();
      break;
    }
    case 'redact': {
      ctx.globalAlpha = 1;
      it.rects.forEach(([x0, y0, x1, y1]) => {
        ctx.fillStyle = 'rgba(17,19,24,.88)';
        ctx.fillRect(x0 * f, y0 * f, (x1 - x0) * f, (y1 - y0) * f);
      });
      break;
    }
    case 'ink': {
      ctx.strokeStyle = it.color;
      ctx.lineWidth = Math.max(1, it.width * f);
      ctx.lineJoin = 'round';
      ctx.lineCap = 'round';
      ctx.beginPath();
      it.points.forEach(([x, y], i) => (i ? ctx.lineTo(x * f, y * f) : ctx.moveTo(x * f, y * f)));
      ctx.stroke();
      break;
    }
    case 'arrow': {
      const [[x0, y0], [x1, y1]] = it.points;
      ctx.strokeStyle = it.color;
      ctx.lineWidth = lw;
      ctx.beginPath();
      ctx.moveTo(x0 * f, y0 * f);
      ctx.lineTo(x1 * f, y1 * f);
      ctx.stroke();
      const ang = Math.atan2(y1 - y0, x1 - x0);
      const head = Math.max(6, (it.width || 2) * 3.2) * f;
      for (const d of [2.6, -2.6]) {
        ctx.beginPath();
        ctx.moveTo(x1 * f, y1 * f);
        ctx.lineTo(x1 * f + head * Math.cos(ang + d), y1 * f + head * Math.sin(ang + d));
        ctx.stroke();
      }
      break;
    }
    case 'note': {
      const [x0, y0] = it.rect;
      const sz = 20 * f;
      ctx.fillStyle = '#ffe066';
      ctx.strokeStyle = '#ca8a04';
      ctx.lineWidth = 1.5;
      ctx.fillRect(x0 * f, y0 * f, sz, sz);
      ctx.strokeRect(x0 * f, y0 * f, sz, sz);
      break;
    }
    case 'text':
    case 'textedit': {
      const [x0, y0, x1, y1] = it.rect;
      const rot = (it.angle || 0) * Math.PI / 180;
      if (rot) {
        const cx = (x0 + x1) / 2 * f, cy = (y0 + y1) / 2 * f;
        ctx.translate(cx, cy);
        ctx.rotate(rot);
        ctx.translate(-cx, -cy);
      }
      if (it.type === 'textedit') {
        ctx.fillStyle = it.bg || '#fff';
        ctx.fillRect(x0 * f, y0 * f, (x1 - x0) * f, (y1 - y0) * f);
      }
      const size = (it.size || 12) * f;
      const fam = cssFontFamily(it.font);
      ctx.fillStyle = it.color || '#111318';
      ctx.font = `${it.italic ? 'italic ' : ''}${it.bold ? '700 ' : '400 '}${size}px ${fam}`;
      ctx.textBaseline = 'top';
      const displayTxt = applyJsTextTransform(String(it.text || ''), it.transform);
      displayTxt.split('\n').forEach((line, i) => ctx.fillText(line, x0 * f, y0 * f + i * size * 1.25));
      break;
    }
    case 'stamp': {
      const [x0, y0, x1, y1] = it.rect;
      ctx.fillStyle = hexA(it.color || '#d93025', 0.08);
      ctx.fillRect(x0 * f, y0 * f, (x1 - x0) * f, (y1 - y0) * f);
      ctx.strokeStyle = it.color || '#d93025';
      ctx.lineWidth = 2.2 * f;
      ctx.strokeRect(x0 * f, y0 * f, (x1 - x0) * f, (y1 - y0) * f);
      ctx.fillStyle = it.color || '#d93025';
      ctx.font = `700 ${Math.max(8, (y1 - y0) * 0.42) * f}px Helvetica, Arial, sans-serif`;
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.fillText(String(it.text || '').toUpperCase(), (x0 + x1) / 2 * f, (y0 + y1) / 2 * f);
      break;
    }
    case 'formfield': {
      const [x0, y0, x1, y1] = it.rect;
      ctx.fillStyle = 'rgba(37,99,235,.12)';
      ctx.strokeStyle = '#2563eb';
      ctx.lineWidth = 1.4;
      ctx.fillRect(x0 * f, y0 * f, (x1 - x0) * f, (y1 - y0) * f);
      ctx.strokeRect(x0 * f, y0 * f, (x1 - x0) * f, (y1 - y0) * f);
      ctx.fillStyle = '#1d4fd0';
      ctx.font = `600 ${Math.max(8, 9 * f)}px sans-serif`;
      ctx.textBaseline = 'top';
      ctx.fillText(`${it.name} (${it.fieldType})`, x0 * f + 3, y0 * f + 2);
      break;
    }
    case 'image': {
      const src = it.image;
      const cached = S.images[src];
      const [x0, y0, x1, y1] = it.rect;
      if (cached && cached.complete) {
        ctx.drawImage(cached, x0 * f, y0 * f, (x1 - x0) * f, (y1 - y0) * f);
      } else if (!cached) {
        const im = new Image();
        im.onload = drawOverlay;
        im.src = src;
        S.images[src] = im;
      }
      ctx.strokeStyle = 'rgba(37,99,235,.5)';
      ctx.setLineDash([4, 3]);
      ctx.lineWidth = 1;
      ctx.strokeRect(x0 * f, y0 * f, (x1 - x0) * f, (y1 - y0) * f);
      break;
    }
  }
  ctx.restore();
}

function hexA(hex, a) {
  const h = String(hex).replace('#', '');
  const n = h.length === 3 ? h.split('').map((c) => c + c).join('') : h;
  const r = parseInt(n.slice(0, 2), 16), g = parseInt(n.slice(2, 4), 16), b = parseInt(n.slice(4, 6), 16);
  return `rgba(${r},${g},${b},${a})`;
}

/* ---------------------------------------------------------------- pointer -- */
const canvas = $('#overlay');
canvas.addEventListener('pointerdown', onDown);
canvas.addEventListener('pointermove', onMove);
canvas.addEventListener('pointerup', onUp);
canvas.addEventListener('pointercancel', onUp);

function toPt(e) {
  const r = canvas.getBoundingClientRect();
  const meta = S.doc.pages[S.page];
  return {
    x: clamp(((e.clientX - r.left) / r.width) * meta.width, 0, meta.width),
    y: clamp(((e.clientY - r.top) / r.height) * meta.height, 0, meta.height),
  };
}

function hitPendingItem(p) {
  for (let i = S.pending.length - 1; i >= 0; i--) {
    const it = S.pending[i];
    if (it.page !== S.page) continue;
    const b = itemBounds(it);
    if (!b) continue;
    if (p.x >= b[0] - 4 && p.x <= b[2] + 6 && p.y >= b[1] - 4 && p.y <= b[3] + 6) {
      const onHandle = it.rect && Math.abs(p.x - b[2]) <= 10 && Math.abs(p.y - b[3]) <= 10;
      return { idx: i, onHandle };
    }
  }
  return null;
}

function onDown(e) {
  if (!S.doc) return;
  const p = toPt(e);
  const t = S.tool;

  if (t === 'select') {
    if (S.selectMode === 'text') return;
    const hit = S.selectMode === 'items' ? hitPendingItem(p) : null;
    if (hit) {
      S.selectedIdx = hit.idx;
      canvas.setPointerCapture(e.pointerId);
      S.drag = { mode: hit.onHandle ? 'resize' : 'move', idx: hit.idx, last: p };
      drawOverlay();
      renderPanel();
    } else {
      // Pan / drag the zoomed page inside #scroll
      S.selectedIdx = -1;
      const sc = $('#scroll');
      canvas.setPointerCapture(e.pointerId);
      canvas.style.cursor = 'grabbing';
      S.drag = {
        mode: 'pan',
        startX: e.clientX,
        startY: e.clientY,
        scrollLeft: sc.scrollLeft,
        scrollTop: sc.scrollTop,
      };
      drawOverlay();
      renderPanel();
    }
    return;
  }

  if (t === 'tools') return;

  if (t === 'translate') {
    const b = pickBlock(p);
    if (b) {
      S.txBlock = b;
      S.txPreview = '';
      drawOverlay();
      renderPanel();
      previewTranslateBlock(b);
    }
    return;
  }

  if (t === 'text') {
    e.preventDefault();
    const hit = hitPendingItem(p);
    if (hit && S.pending[hit.idx]?.type === 'text') {
      closeTextEditor();
      S.selectedIdx = hit.idx;
      canvas.setPointerCapture(e.pointerId);
      S.drag = { mode: hit.onHandle ? 'resize' : 'move', idx: hit.idx, last: p };
      drawOverlay();
      renderPanel();
      return;
    }
    S.selectedIdx = -1;
    openTextEditor(p);
    return;
  }

  if (t === 'stamp') {
    if (S.stampImg) {
      const im = S.images[S.stampImg];
      const w = parseFloat($('#stampW')?.value || '160') || 160;
      const ratio = im && im.naturalWidth ? im.naturalHeight / im.naturalWidth : 0.6;
      pushItem({ type: 'image', page: S.page, image: S.stampImg, rect: [p.x, p.y, p.x + w, p.y + w * ratio] });
    } else {
      const w = 150, h = 38;
      pushItem({ type: 'stamp', page: S.page, text: S.stampText, color: S.stampColor, rect: [p.x, p.y, p.x + w, p.y + h] });
    }
    return;
  }

  if (t === 'sign') {
    if (!S.sig) { toast('Create or upload a signature first (right panel)', 'err'); return; }
    const im = S.images[S.sig];
    const w = parseFloat($('#sigW')?.value || '160') || 160;
    const ratio = im && im.naturalWidth ? im.naturalHeight / im.naturalWidth : 0.35;
    pushItem({ type: 'image', page: S.page, image: S.sig, rect: [p.x, p.y, p.x + w, p.y + w * ratio] });
    return;
  }

  if (t === 'edit') {
    if (S.editMode === 'words') {
      const w = pickWord(p);
      if (w) {
        e.preventDefault();
        selectEditableWord(w);
      } else {
        S.activeWord = null;
        closeTextEditor();
        renderPanel();
        drawOverlay();
      }
      return;
    }
    if (S.editMode === 'blocks') {
      const blk = pickBlock(p);
      if (blk) {
        e.preventDefault();
        selectEditableBlock(blk);
      } else {
        S.activeBlock = null;
        closeTextEditor();
        renderPanel();
        drawOverlay();
      }
      return;
    }
    const hit = pickHit(p);
    if (hit) { S.activeHit = hit; drawOverlay(); renderPanel(); }
    return;
  }

  if (t === 'form') {
    if (S.formMode === 'fill') {
      const fd = S.doc.fields.find((f) => f.page === S.page && p.x >= f.rect[0] && p.x <= f.rect[2] && p.y >= f.rect[1] && p.y <= f.rect[3]);
      if (fd) {
        const inp = document.querySelector(`[data-field="${CSS.escape(fd.name)}"]`);
        if (inp) { inp.focus(); inp.scrollIntoView({ block: 'center', behavior: 'smooth' }); }
      }
      return;
    }
    // Create form field drag
    canvas.setPointerCapture(e.pointerId);
    S.drag = { kind: 'formfield', page: S.page, start: p, cur: p };
    drawOverlay();
    return;
  }

  canvas.setPointerCapture(e.pointerId);
  if (t === 'ink') {
    S.drag = { kind: 'ink', page: S.page, points: [[p.x, p.y]] };
  } else if (t === 'shape' && (S.shapeKind === 'arrow' || S.shapeKind === 'line')) {
    S.drag = { kind: S.shapeKind, page: S.page, points: [[p.x, p.y], [p.x, p.y]] };
  } else if (t === 'shape') {
    S.drag = { kind: S.shapeKind, page: S.page, start: p, cur: p };
  } else if (t === 'crop') {
    S.drag = { kind: 'crop', page: S.page, start: p, cur: p };
  } else {
    S.drag = { kind: t, page: S.page, start: p, cur: p };
  }
  drawOverlay();
}

function onMove(e) {
  if (!S.drag) {
    if (S.doc && S.tool === 'edit') {
      if (S.editMode === 'words') {
        const hov = pickWord(toPt(e));
        if (hov !== S.hoverWord) { S.hoverWord = hov; drawOverlay(); }
      } else if (S.editMode === 'blocks') {
        const hov = pickBlock(toPt(e));
        if (hov !== S.hoverBlock) { S.hoverBlock = hov; drawOverlay(); }
      }
    } else if (S.doc && S.tool === 'translate') {
      const hov = pickBlock(toPt(e));
      if (hov !== S.hoverBlock) { S.hoverBlock = hov; drawOverlay(); }
    }
    return;
  }
  const p = toPt(e);
  const d = S.drag;

  if (d.mode === 'pan') {
    const sc = $('#scroll');
    sc.scrollLeft = d.scrollLeft - (e.clientX - d.startX);
    sc.scrollTop = d.scrollTop - (e.clientY - d.startY);
    return;
  }

  if (d.mode === 'move' || d.mode === 'resize') {
    const it = S.pending[d.idx];
    if (!it) return;
    const dx = p.x - d.last.x;
    const dy = p.y - d.last.y;
    d.last = p;
    if (d.mode === 'resize' && it.rect) {
      it.rect[2] = Math.max(it.rect[0] + 12, p.x);
      it.rect[3] = Math.max(it.rect[1] + 10, p.y);
    } else if (it.rect) {
      it.rect = [it.rect[0] + dx, it.rect[1] + dy, it.rect[2] + dx, it.rect[3] + dy];
    } else if (it.rects) {
      it.rects = it.rects.map(([a, b, c, dd]) => [a + dx, b + dy, c + dx, dd + dy]);
    } else if (it.points) {
      it.points = it.points.map(([x, y]) => [x + dx, y + dy]);
    }
    if (S.tool === 'text' && it.type === 'text' && it.rect) {
      const tx = $('#txX'), ty = $('#txY'), tw = $('#txW');
      if (tx) tx.value = Math.round(it.rect[0]);
      if (ty) ty.value = Math.round(it.rect[1]);
      if (tw) tw.value = Math.round(it.rect[2] - it.rect[0]);
    }
    drawOverlay();
    return;
  }

  if (d.kind === 'ink') {
    const last = d.points[d.points.length - 1];
    if (Math.hypot(p.x - last[0], p.y - last[1]) > 1.2) d.points.push([p.x, p.y]);
  } else if (d.kind === 'arrow' || d.kind === 'line') {
    d.points[1] = [p.x, p.y];
  } else {
    d.cur = p;
    if (d.kind === 'crop') S.cropRect = norm(d.start, d.cur);
  }
  drawOverlay();
}

function onUp() {
  const d = S.drag;
  S.drag = null;
  if (!d) return;
  if (d.mode === 'pan') {
    canvas.style.cursor = S.tool === 'select' && S.selectMode !== 'text' ? 'grab' : '';
    return;
  }
  if (d.mode) return;

  if (d.kind === 'crop') {
    const r = norm(d.start, d.cur);
    if (r[2] - r[0] > 15 && r[3] - r[1] > 15) S.cropRect = r;
    else S.cropRect = null;
    renderPanel();
    drawOverlay();
    return;
  }

  if (d.kind === 'ink') {
    if (d.points.length > 1) pushItem({
      type: 'ink', page: d.page, points: d.points, color: S.color.ink,
      width: S.width, opacity: S.opacity, native: S.nativeAnnot,
    });
  } else if (d.kind === 'arrow' || d.kind === 'line') {
    const [[x0, y0], [x1, y1]] = d.points;
    if (Math.hypot(x1 - x0, y1 - y0) > 4) pushItem({
      type: d.kind, page: d.page, points: d.points, color: S.color.shape,
      width: S.width, opacity: S.opacity, native: S.nativeAnnot,
    });
  } else if (d.kind === 'highlight') {
    const r = norm(d.start, d.cur);
    if (r[2] - r[0] > 3 && r[3] - r[1] > 3) pushItem({
      type: 'highlight', page: d.page, rect: r, color: S.color.highlight,
      opacity: S.hlOpacity, native: S.nativeAnnot,
    });
  } else if (d.kind === 'rect' || d.kind === 'ellipse') {
    const r = norm(d.start, d.cur);
    if (r[2] - r[0] > 3 && r[3] - r[1] > 3) pushItem({
      type: d.kind, page: d.page, rect: r, color: S.color.shape,
      fill: S.color.fill || undefined, width: S.width, opacity: S.opacity, native: S.nativeAnnot,
    });
  } else if (d.kind === 'redact') {
    const r = norm(d.start, d.cur);
    if (r[2] - r[0] > 2 && r[3] - r[1] > 2) pushItem({ type: 'redact', page: d.page, rects: [r] });
  } else if (d.kind === 'formfield') {
    const r = norm(d.start, d.cur);
    if (r[2] - r[0] > 10 && r[3] - r[1] > 10) {
      const opts = S.newFieldOptions.split(',').map((s) => s.trim()).filter(Boolean);
      pushItem({
        type: 'formfield', page: d.page, rect: r,
        fieldType: S.newFieldType, name: S.newFieldName || `field_${S.pending.length + 1}`,
        options: opts,
      });
      S.newFieldName = `field_${S.pending.length + 2}`;
      renderPanel();
    }
  }
  drawOverlay();
}

function dragToItem(d) {
  if (d.kind === 'ink') return { type: 'ink', points: d.points, color: S.color.ink, width: S.width, opacity: S.opacity };
  if (d.kind === 'arrow' || d.kind === 'line') return { type: d.kind, points: d.points, color: S.color.shape, width: S.width, opacity: S.opacity };
  if (d.kind === 'crop') return null;
  const r = norm(d.start, d.cur);
  if (d.kind === 'highlight') return { type: 'highlight', rect: r, color: S.color.highlight, opacity: S.hlOpacity };
  if (d.kind === 'rect' || d.kind === 'ellipse') return { type: d.kind, rect: r, color: S.color.shape, fill: S.color.fill || undefined, width: S.width, opacity: S.opacity };
  if (d.kind === 'redact') return { type: 'redact', rects: [r] };
  if (d.kind === 'formfield') return { type: 'formfield', rect: r, fieldType: S.newFieldType, name: S.newFieldName };
  return null;
}

function norm(a, b) {
  return [Math.min(a.x, b.x), Math.min(a.y, b.y), Math.max(a.x, b.x), Math.max(a.y, b.y)].map((v) => +v.toFixed(2));
}

function pickHit(p) {
  return S.hits.filter((h) => h.page === S.page)
    .find((h) => p.x >= h.rect[0] - 2 && p.x <= h.rect[2] + 2 && p.y >= h.rect[1] - 2 && p.y <= h.rect[3] + 2) || null;
}

function pushItem(item) {
  S.pending.push(item);
  markDirty();
  drawOverlay();
}

/* ---------------------------------------------------------- inline typing -- */
function applyJsTextTransform(txt, mode) {
  if (!mode || mode === 'none') return txt;
  if (mode === 'uppercase') return txt.toUpperCase();
  if (mode === 'lowercase') return txt.toLowerCase();
  if (mode === 'capitalize') return txt.toLowerCase().replace(/\b\w/g, (c) => c.toUpperCase());
  return txt;
}

// Bind drag handle on #textEditor so both Add Text and Edit Paragraphs boxes can be dragged on the page!
(function bindTextDragBar() {
  const bar = $('#textDragBar');
  const ed = $('#textEditor');
  if (!bar || !ed) return;
  let dragging = null;
  bar.addEventListener('pointerdown', (e) => {
    e.preventDefault();
    e.stopPropagation();
    bar.setPointerCapture(e.pointerId);
    const meta = S.doc?.pages[S.page];
    const disp = meta ? ($('#pageImg').clientWidth / meta.width) : 1;
    dragging = {
      startX: e.clientX,
      startY: e.clientY,
      origLeft: parseFloat(ed.style.left) || 0,
      origTop: parseFloat(ed.style.top) || 0,
      disp,
    };
  });
  bar.addEventListener('pointermove', (e) => {
    if (!dragging) return;
    const nl = Math.max(0, dragging.origLeft + (e.clientX - dragging.startX));
    const nt = Math.max(0, dragging.origTop + (e.clientY - dragging.startY));
    ed.style.left = `${nl}px`;
    ed.style.top = `${nt}px`;
    const ptX = +(nl / dragging.disp).toFixed(2);
    const ptY = +(nt / dragging.disp).toFixed(2);
    if (S.editing) {
      S.editing.p = { x: ptX, y: ptY };
    } else if (S.activeBlock) {
      const w = S.activeBlock.rect[2] - S.activeBlock.rect[0];
      const h = S.activeBlock.rect[3] - S.activeBlock.rect[1];
      S.activeBlock.rect = [ptX, ptY, +(ptX + w).toFixed(2), +(ptY + h).toFixed(2)];
      const bx = $('#ebX'), by = $('#ebY');
      if (bx) bx.value = Math.round(ptX);
      if (by) by.value = Math.round(ptY);
      drawOverlay();
    }
  });
  bar.addEventListener('pointerup', () => { dragging = null; });
  bar.addEventListener('pointercancel', () => { dragging = null; });
})();

function openTextEditor(p) {
  const ed = $('#textEditor');
  const input = $('#textInput');
  const meta = S.doc.pages[S.page];
  const img = $('#pageImg');
  const disp = img.clientWidth / meta.width;
  ed.hidden = false;
  ed.style.left = `${p.x * disp}px`;
  ed.style.top = `${p.y * disp}px`;
  ed.style.width = `${Math.max(150, Math.min(320, meta.width - p.x - 8) * disp)}px`;
  input.value = '';
  input.style.fontFamily = cssFontFamily(S.font);
  input.style.fontSize = `${Math.max(11, S.size * disp)}px`;
  input.style.fontWeight = S.bold ? '700' : '400';
  input.style.fontStyle = S.italic ? 'italic' : 'normal';
  input.style.textTransform = S.textTransform === 'none' ? 'none' : S.textTransform;
  input.style.color = S.color.text || '#111318';
  input.style.height = '34px';
  requestAnimationFrame(() => input.focus());
  S.editing = { p, disp };
  input.onkeydown = (e) => {
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); commitText(); }
    if (e.key === 'Escape') closeTextEditor();
  };
  input.oninput = () => { input.style.height = 'auto'; input.style.height = `${input.scrollHeight}px`; };
}

function commitText() {
  const value = $('#textInput').value;
  if (!S.editing) return;
  if (value.trim()) {
    const { p, disp } = S.editing;
    const w = Math.max(60, ($('#textEditor').offsetWidth || 160) / disp);
    const lines = value.split('\n').length;
    const h = S.size * 1.35 * lines + 4;
    if (S.textMode === 'note') {
      pushItem({ type: 'note', page: S.page, rect: [p.x, p.y, p.x + 20, p.y + 20], text: value, color: '#ffe066' });
    } else {
      pushItem({
        type: 'text', page: S.page, rect: [p.x, p.y, p.x + w, p.y + h],
        text: value, size: S.size, color: S.color.text,
        font: S.font, bold: S.bold, italic: S.italic,
        transform: S.textTransform, angle: S.textAngle, native: S.nativeAnnot,
      });
      S.selectedIdx = S.pending.length - 1;
      renderPanel();
    }
  }
  closeTextEditor();
}

function closeTextEditor() {
  const ed = $('#textEditor');
  ed.hidden = true;
  ed.classList.remove('wysiwyg');
  const inp = $('#textInput');
  inp.removeAttribute('style');
  S.editing = null;
}

/* ----------------------------------------------------- in-place word edit -- */
async function loadPageWords(pageIdx) {
  if (!S.doc) return;
  try {
    const res = await api(`/api/docs/${S.doc.id}/pages/${pageIdx}/words`);
    if (pageIdx !== S.page) return;
    S.words = res.words || [];
    S.hoverWord = null;
    drawOverlay();
    if (S.tool === 'edit' && S.editMode === 'words') renderPanel();
  } catch (e) {
    toast(`Word detection failed (${e.message}) — restart server if needed`, 'err');
  }
}

function pickWord(p) {
  return S.words.filter((w) => w.page === S.page)
    .find((w) => p.x >= w.rect[0] - 2 && p.x <= w.rect[2] + 2 && p.y >= w.rect[1] - 2 && p.y <= w.rect[3] + 2) || null;
}

function selectEditableWord(w) {
  S.activeWord = { ...w, wordSpacing: 0 };
  openWordWysiwyg(S.activeWord);
  renderPanel();
  drawOverlay();
}

function openWordWysiwyg(w) {
  const ed = $('#textEditor');
  const inp = $('#textInput');
  const meta = S.doc.pages[S.page];
  const img = $('#pageImg');
  const disp = img.clientWidth / meta.width;
  ed.hidden = false;
  ed.classList.add('wysiwyg');
  ed.style.left = `${w.rect[0] * disp}px`;
  ed.style.top = `${w.rect[1] * disp}px`;
  inp.value = w.text;
  syncWordWysiwygStyle(w, disp);
  requestAnimationFrame(() => { inp.focus(); inp.select(); });
  inp.oninput = () => {
    w.text = inp.value;
    const panelInp = $('#ewText');
    if (panelInp && panelInp.value !== inp.value) panelInp.value = inp.value;
    syncWordWysiwygStyle(w, disp);
  };
  inp.onkeydown = (e) => {
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); applyWordEdit(); }
    if (e.key === 'Escape') { S.activeWord = null; closeTextEditor(); renderPanel(); drawOverlay(); }
  };
}

function syncWordWysiwygStyle(w, disp) {
  const ed = $('#textEditor');
  const inp = $('#textInput');
  if (ed.hidden || !w) return;
  const meta = S.doc.pages[S.page];
  const d = disp || ($('#pageImg').clientWidth / meta.width);
  const fam = cssFontFamily(w.font);
  const origW = (w.rect[2] - w.rect[0]) * d;
  const estW = Math.max(origW + 10, (w.text.length + 1) * w.size * d * 0.62 + 12);
  const maxW = Math.max(60, (meta.width - w.rect[0] - 12) * d);
  ed.style.width = `${Math.min(maxW, estW)}px`;
  inp.style.fontFamily = fam;
  inp.style.fontSize = `${Math.max(8, w.size * d)}px`;
  inp.style.fontWeight = w.bold ? '700' : '400';
  inp.style.fontStyle = w.italic ? 'italic' : 'normal';
  inp.style.color = w.color || '#111318';
  inp.style.background = w.bg || '#ffffff';
  inp.style.lineHeight = '1.2';
  inp.style.minHeight = `${Math.max(18, (w.rect[3] - w.rect[1]) * d + 4)}px`;
  inp.style.height = 'auto';
  inp.style.height = `${Math.max((w.rect[3] - w.rect[1]) * d + 4, inp.scrollHeight)}px`;
}

async function applyWordEdit(overrideText = null) {
  const w = S.activeWord;
  if (!w || !S.doc) return;
  const text = overrideText !== null ? overrideText : w.text;
  busy(true);
  try {
    const res = await api(`/api/docs/${S.doc.id}/edit-word`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        page: w.page,
        blockNo: w.blockNo,
        lineNo: w.lineNo,
        wordNo: w.wordNo,
        text,
        rawFont: w.rawFont,
        font: w.font,
        bold: w.bold,
        italic: w.italic,
        size: w.size,
        color: w.color,
        wordSpacing: w.wordSpacing || 0,
      }),
    });
    S.activeWord = null;
    closeTextEditor();
    adopt(res.info);
    const ly = res.layout || {};
    const extra = ly.reflowedPage ? ` · page reflowed (+${Math.round(ly.deltaY)}pt)` : (ly.wrapped ? ' · wrapped to next line' : '');
    toast(`Word updated${extra}`);
  } catch (e) { toast(e.message, 'err'); } finally { busy(false); }
}

/* ----------------------------------------------------- in-place block edit -- */
async function loadPageBlocks(pageIdx) {
  if (!S.doc) return;
  try {
    const res = await api(`/api/docs/${S.doc.id}/pages/${pageIdx}/blocks`);
    if (pageIdx !== S.page) return;
    S.blocks = res.blocks || [];
    S.hoverBlock = null;
    drawOverlay();
  } catch (_) {}
}

function pickBlock(p) {
  return S.blocks.filter((b) => b.page === S.page)
    .find((b) => p.x >= b.rect[0] - 3 && p.x <= b.rect[2] + 3 && p.y >= b.rect[1] - 3 && p.y <= b.rect[3] + 3) || null;
}

function selectEditableBlock(blk) {
  S.activeBlock = {
    ...blk,
    origRect: [...blk.rect],
    rect: [...blk.rect],
    layoutMode: 'reflow',
  };
  openBlockWysiwyg(S.activeBlock);
  renderPanel();
  drawOverlay();
}

function openBlockWysiwyg(b) {
  const ed = $('#textEditor');
  const inp = $('#textInput');
  const meta = S.doc.pages[S.page];
  const img = $('#pageImg');
  const disp = img.clientWidth / meta.width;
  ed.hidden = false;
  ed.classList.add('wysiwyg');
  ed.style.left = `${b.rect[0] * disp}px`;
  ed.style.top = `${b.rect[1] * disp}px`;
  ed.style.width = `${Math.max(40, (b.rect[2] - b.rect[0]) * disp + 12)}px`;
  inp.value = b.text;
  syncWysiwygStyle(b, disp);
  inp.focus();
  inp.oninput = () => {
    b.text = inp.value;
    inp.style.height = 'auto';
    inp.style.height = `${inp.scrollHeight}px`;
  };
  inp.onkeydown = (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') { e.preventDefault(); applyBlockEdit(); }
    if (e.key === 'Escape') { S.activeBlock = null; closeTextEditor(); renderPanel(); drawOverlay(); }
  };
}

function syncWysiwygStyle(b, disp) {
  const ed = $('#textEditor');
  const inp = $('#textInput');
  if (ed.hidden || !b) return;
  const meta = S.doc.pages[S.page];
  const d = disp || ($('#pageImg').clientWidth / meta.width);
  const fam = cssFontFamily(b.font);
  ed.style.left = `${b.rect[0] * d}px`;
  ed.style.top = `${b.rect[1] * d}px`;
  ed.style.width = `${Math.max(40, (b.rect[2] - b.rect[0]) * d + 12)}px`;
  inp.style.fontFamily = fam;
  inp.style.fontSize = `${Math.max(8, b.size * d)}px`;
  inp.style.fontWeight = b.bold ? '700' : '400';
  inp.style.fontStyle = b.italic ? 'italic' : 'normal';
  inp.style.color = b.color || '#111318';
  inp.style.background = b.bg || '#ffffff';
  inp.style.lineHeight = String(b.lineHeight || 1.28);
  inp.style.wordSpacing = `${(b.wordSpacing || 0) * d}px`;
  inp.style.textAlign = b.align || 'left';
  inp.style.height = 'auto';
  inp.style.height = `${Math.max((b.rect[3] - b.rect[1]) * d + 6, inp.scrollHeight)}px`;
}

async function applyBlockEdit() {
  const b = S.activeBlock;
  if (!b || !S.doc) return;
  busy(true);
  try {
    const res = await api(`/api/docs/${S.doc.id}/edit-text`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        page: b.page,
        origRect: b.origRect,
        rect: b.rect,
        text: b.text,
        rawFont: b.rawFont,
        font: b.font,
        bold: b.bold,
        italic: b.italic,
        size: b.size,
        color: b.color,
        bg: b.bg,
        lineHeight: b.lineHeight,
        wordSpacing: b.wordSpacing,
        align: b.align,
        layoutMode: b.layoutMode,
      }),
    });
    S.activeBlock = null;
    closeTextEditor();
    adopt(res.info);
    const ly = res.layout || {};
    const extra = ly.reflowed ? ` · reflowed page (+${Math.round(ly.deltaY)}pt)` : (b.layoutMode === 'autofit' ? ` · fitted at ${ly.fontSize}pt` : '');
    toast(`Text updated${extra}`);
  } catch (e) { toast(e.message, 'err'); } finally { busy(false); }
}

/* ------------------------------------------------------------------ panel -- */
function renderPanel() {
  const p = $('#panel');
  const t = S.tool;
  let html = '';

  if (!S.doc) {
    p.innerHTML = `<h3>${esc(tr('pGettingStarted'))}</h3><p class="hint">${esc(tr('pLoadHint'))}</p>`;
    return;
  }

  if (t === 'select') {
    const pg = S.doc.pages[S.page];
    html = `<h3>${esc(tr('pSelectInspect'))}</h3>
      <div class="seg">
        <button data-selmode="items" class="${S.selectMode === 'items' ? 'on' : ''}">${esc(tr('pMoveResize'))}</button>
        <button data-selmode="pan" class="${S.selectMode === 'pan' ? 'on' : ''}">${esc(tr('pPanPage'))}</button>
        <button data-selmode="text" class="${S.selectMode === 'text' ? 'on' : ''}">${esc(tr('pCopyText'))}</button>
      </div>`;
    if (S.selectMode === 'pan') {
      html += `<div class="info-card ok"><div class="ic-title">${esc(tr('pPanCardTitle'))}</div>${esc(tr('pPanCard'))}</div>`;
    }
    if (S.selectedIdx >= 0 && S.pending[S.selectedIdx]) {
      const it = S.pending[S.selectedIdx];
      html += `<div class="info-card ok"><div class="ic-title">${esc(it.type)}</div>${esc(tr('selHint'))}</div>
        <button class="btn danger sm" id="delSelected" style="width:100%;margin-bottom:12px">${esc(tr('pDelSelected'))}</button>`;
    }
    html += `<div class="docmeta">
        <div class="kv"><span>${esc(tr('pPages'))}</span><b>${S.doc.pages.length}</b></div>
        <div class="kv"><span>${esc(tr('pPageSize'))}</span><b>${Math.round(pg.width)} × ${Math.round(pg.height)} pt</b></div>
        <div class="kv"><span>${esc(tr('pFileSize'))}</span><b>${fmtBytes(S.doc.sizeBytes)}</b></div>
        <div class="kv"><span>${esc(tr('pFormFields'))}</span><b>${S.doc.fields.length}</b></div>
        <div class="kv"><span>${esc(tr('pVersion'))}</span><b>v${S.doc.version}</b></div>
        <div class="kv"><span>${esc(tr('pPending'))}</span><b>${S.pending.length}</b></div>
      </div>
      <h4>${esc(tr('pShortcuts'))}</h4>
      <div class="shortcut-grid">
        <div class="shortcut-row"><span>${esc(tr('undo'))}</span><kbd>Ctrl Z</kbd></div>
        <div class="shortcut-row"><span>${esc(tr('redo'))}</span><kbd>Ctrl Y</kbd></div>
        <div class="shortcut-row"><span>${esc(tr('save'))}</span><kbd>Ctrl S</kbd></div>
        <div class="shortcut-row"><span>${esc(tr('pFind'))}</span><kbd>Ctrl F</kbd></div>
        <div class="shortcut-row"><span>${esc(tr('turnPage'))}</span><kbd>← →</kbd></div>
        <div class="shortcut-row"><span>${esc(tr('removeSel'))}</span><kbd>Del</kbd></div>
      </div>`;
  }

  if (t === 'highlight') {
    html = `<h3>${esc(tr('pHighlight'))}</h3>
      <div class="swatches">${HIGHLIGHT_PALETTE.map((c) => swatch(c.hex, S.color.highlight, 'highlight', S.lang === 'fr' ? c.nameFr : c.nameEn)).join('')}</div>
      ${rangeRow(tr('opacity'), 'hlOpRange', S.hlOpacity, 0.15, 0.85, 0.05)}
      <label class="field-row" style="justify-content:flex-start;gap:8px">
        <input type="checkbox" id="nativeAnnot" ${S.nativeAnnot ? 'checked' : ''} /> ${esc(tr('nativeAnnot'))}
      </label>
      <div class="info-card"><div class="ic-title">${esc(tr('hlNoteTitle'))}</div>${esc(tr('hlNote'))}</div>`;
  }

  if (t === 'ink') {
    html = `<h3>${esc(tr('pFreehand'))}</h3>
      <div class="swatches">${PAGE_PALETTE.map((c) => swatch(c, S.color.ink, 'ink')).join('')}</div>
      ${rangeRow(tr('stroke'), 'inkWidth', S.width, 0.5, 10, 0.5)}
      ${rangeRow(tr('opacity'), 'opRange', S.opacity, 0.15, 1, 0.05)}
      <label class="field-row" style="justify-content:flex-start;gap:8px">
        <input type="checkbox" id="nativeAnnot" ${S.nativeAnnot ? 'checked' : ''} /> ${esc(tr('nativeInk'))}
      </label>`;
  }

  if (t === 'shape') {
    html = `<h3>${esc(tr('pShapes'))}</h3>
      <div class="seg">
        ${['rect', 'ellipse', 'line', 'arrow'].map((k) => `<button data-shape="${k}" class="${S.shapeKind === k ? 'on' : ''}">${esc(tr(k))}</button>`).join('')}
      </div>
      <div class="field-row"><span>${esc(tr('stroke'))}</span></div>
      <div class="swatches">${PAGE_PALETTE.map((c) => swatch(c, S.color.shape, 'shape')).join('')}</div>
      ${(S.shapeKind === 'rect' || S.shapeKind === 'ellipse') ? `
        <div class="field-row"><span>${esc(tr('fillOpt'))}</span>
          <select id="fillSelect">
            <option value="" ${!S.color.fill ? 'selected' : ''}>${esc(tr('none'))}</option>
            ${PAGE_PALETTE.map((c) => `<option value="${c}" ${S.color.fill === c ? 'selected' : ''}>${c}</option>`).join('')}
          </select>
        </div>` : ''}
      ${rangeRow(tr('thickness'), 'shapeWidth', S.width, 0.5, 10, 0.5)}
      ${rangeRow(tr('opacity'), 'opRange', S.opacity, 0.15, 1, 0.05)}
      <label class="field-row" style="justify-content:flex-start;gap:8px">
        <input type="checkbox" id="nativeAnnot" ${S.nativeAnnot ? 'checked' : ''} /> ${esc(tr('nativeAnnot'))}
      </label>`;
  }

  if (t === 'text') {
    const sel = S.selectedIdx >= 0 && S.pending[S.selectedIdx]?.type === 'text' ? S.pending[S.selectedIdx] : null;
    const curFont = sel ? (sel.font || 'helv') : S.font;
    const curBold = sel ? !!sel.bold : S.bold;
    const curItalic = sel ? !!sel.italic : S.italic;
    const curSize = sel ? (sel.size || 12) : S.size;
    const curTf = sel ? (sel.transform || 'none') : S.textTransform;
    const curAng = sel ? (sel.angle || 0) : S.textAngle;
    const curColor = sel ? (sel.color || S.color.text) : S.color.text;
    html = `<h3>${esc(tr('pTextNotes'))}</h3>
      <div class="seg">
        <button data-tmode="text" class="${S.textMode === 'text' ? 'on' : ''}">${esc(tr('textBox'))}</button>
        <button data-tmode="note" class="${S.textMode === 'note' ? 'on' : ''}">${esc(tr('stickyNote'))}</button>
      </div>
      ${S.textMode === 'text' ? `
        <div class="swatches">${PAGE_PALETTE.map((c) => swatch(c, curColor, 'text')).join('')}</div>
        <div class="field-row"><span>${esc(tr('font'))}</span>
          <select id="fontFam">${fontOptionsHtml(curFont)}</select>
        </div>
        <div class="field-row" style="justify-content:flex-start;gap:14px">
          <label><input type="checkbox" id="fontBold" ${curBold ? 'checked' : ''} /> <b>${esc(tr('bold'))}</b></label>
          <label><input type="checkbox" id="fontItalic" ${curItalic ? 'checked' : ''} /> <i>${esc(tr('italic'))}</i></label>
        </div>
        <div class="field-row"><span>${esc(tr('textTransform'))}</span></div>
        <div class="seg">
          <button data-ttf="none" class="${curTf === 'none' ? 'on' : ''}" title="Normal">Aa</button>
          <button data-ttf="uppercase" class="${curTf === 'uppercase' ? 'on' : ''}" title="UPPERCASE">AA</button>
          <button data-ttf="lowercase" class="${curTf === 'lowercase' ? 'on' : ''}" title="lowercase">aa</button>
          <button data-ttf="capitalize" class="${curTf === 'capitalize' ? 'on' : ''}" title="Capitalize">Ab</button>
        </div>
        ${rangeRow(tr('fontSize'), 'fontSize', curSize, 6, 64, 1)}
        ${rangeRow(tr('rotateDeg'), 'textAngle', curAng, -180, 180, 5)}
        ${sel ? `
          <div class="pos-grid">
            <label>X (pt)<input type="number" id="txX" value="${Math.round(sel.rect[0])}" /></label>
            <label>Y (pt)<input type="number" id="txY" value="${Math.round(sel.rect[1])}" /></label>
            <label>${esc(tr('width'))}<input type="number" id="txW" value="${Math.round(sel.rect[2] - sel.rect[0])}" min="24" /></label>
          </div>` : ''}
        <label class="field-row" style="justify-content:flex-start;gap:8px">
          <input type="checkbox" id="nativeAnnot" ${S.nativeAnnot ? 'checked' : ''} /> ${esc(tr('nativeFreeText'))}
        </label>
        <div class="info-card">${esc(tr('textCard'))} ${esc(tr('dragToMove'))}</div>` : `<div class="info-card">${esc(tr('noteCard'))}</div>`}`;
  }

  if (t === 'stamp') {
    html = `<h3>${esc(tr('pStampsImages'))}</h3>
      <div class="stamp-grid">
        ${STAMPS.map((st) => `<button class="stamp-btn${!S.stampImg && S.stampText === st.text ? ' on' : ''}" data-stext="${esc(st.text)}" data-scol="${st.color}" style="color:${st.color}">${esc(st.text)}</button>`).join('')}
      </div>
      <div class="field-row"><span>${esc(tr('custom'))}</span><input type="text" id="customStamp" value="${esc(S.stampText)}" placeholder="${esc(tr('stampPh'))}" /></div>
      <h4>${esc(tr('orInsertImg'))}</h4>
      <div class="field-row"><input type="file" id="imgUpload" accept="image/png,image/jpeg,image/webp" style="flex:1" /></div>
      <div class="field-row"><span>${esc(tr('imgWidth'))}</span><input type="number" id="stampW" value="160" min="30" max="500" /></div>
      <div class="info-card${S.stampImg ? ' ok' : ''}">${esc(S.stampImg ? tr('imgReady') : tr('stampReady'))}</div>`;
  }

  if (t === 'sign') {
    html = `<h3>${esc(tr('pSignature'))}</h3>
      <div class="info-card" style="margin-top:0">${esc(tr('signHint'))}</div>
      <canvas class="pad" id="sigPad" width="512" height="256"></canvas>
      <div class="field-row" style="margin-top:10px">
        <button class="btn sm" id="sigClear">${esc(tr('clearPad'))}</button>
        <button class="btn sm primary" id="sigUse">${esc(tr('useSig'))}</button>
      </div>
      <div class="field-row"><span>${esc(tr('orUpload'))}</span><input type="file" id="sigFile" accept="image/png,image/jpeg" style="flex:1" /></div>
      <div class="field-row"><span>${esc(tr('widthPt'))}</span><input type="number" id="sigW" value="160" min="40" max="400" /></div>
      <div class="info-card${S.sig ? ' ok' : ''}">${esc(S.sig ? tr('sigReady') : tr('sigNone'))}</div>`;
  }

  if (t === 'redact') {
    html = `<h3>${esc(tr('pRedact'))}</h3>
      <div class="info-card warn"><div class="ic-title">${esc(tr('redactTitle'))}</div>${esc(tr('redactWarn'))}</div>
      <div class="info-card">${esc(tr('redactHow'))}</div>
      <div class="stat-pill">${esc(tr('pendingRedactions'))}: <b>${S.pending.filter((x) => x.type === 'redact').length}</b></div>`;
  }

  if (t === 'edit') {
    html = `<h3>${esc(tr('pEditText'))}</h3>
      <div class="seg">
        <button data-emode="words" class="${S.editMode === 'words' ? 'on' : ''}">${esc(tr('pWords'))}</button>
        <button data-emode="blocks" class="${S.editMode === 'blocks' ? 'on' : ''}">${esc(tr('pParagraphs'))}</button>
        <button data-emode="find" class="${S.editMode === 'find' ? 'on' : ''}">${esc(tr('pFind'))}</button>
      </div>`;
    if (S.editMode === 'words') {
      const w = S.activeWord;
      if (!w) {
        html += `<div class="info-card"><div class="ic-title">${esc(tr('wordsCardTitle'))}</div>${esc(tr('wordsCard'))}</div>
          <div class="stat-pill">${esc(tr('detectedWords'))} ${S.page + 1}: <b>${S.words.filter((x) => x.page === S.page).length}</b></div>`;
      } else {
        html += `<div class="detected-badge">
            <div>${esc(tr('detected'))}: <b>${esc(w.rawFont)}</b> · <b>${w.size} pt</b></div>
            <div>${esc(tr('pos'))}: <b>(${Math.round(w.rect[0])}, ${Math.round(w.rect[1])})</b></div>
          </div>
          <div class="field-row"><input type="text" id="ewText" value="${esc(w.text)}" placeholder="${esc(tr('editWordPh'))}" /></div>
          <div class="field-row"><span>${esc(tr('font'))}</span>
            <select id="ewFont">${fontOptionsHtml(w.font)}</select>
          </div>
          <div class="field-row">
            <span>${esc(tr('sizePt'))}</span>
            <input type="number" id="ewSize" value="${w.size}" min="5" max="144" step="0.5" style="max-width:74px" />
            <input type="color" id="ewColor" value="${esc(w.color)}" style="width:32px;height:28px;border:1px solid var(--line);border-radius:6px;padding:1px" />
          </div>
          <div class="field-row" style="justify-content:flex-start;gap:14px">
            <label><input type="checkbox" id="ewBold" ${w.bold ? 'checked' : ''} /> <b>${esc(tr('bold'))}</b></label>
            <label><input type="checkbox" id="ewItalic" ${w.italic ? 'checked' : ''} /> <i>${esc(tr('italic'))}</i></label>
          </div>
          ${rangeRow(tr('wordGap'), 'ewWS', w.wordSpacing || 0, -2, 12, 0.5)}
          <div class="field-row" style="margin-top:10px">
            <button class="btn primary sm" id="ewApply" style="flex:1">${esc(tr('pApplyEnter'))}</button>
            <button class="btn danger sm" id="ewDelete">${esc(tr('pDelete'))}</button>
          </div>
          <div class="info-card">${esc(tr('wordTip'))}</div>`;
      }
    } else if (S.editMode === 'blocks') {
      const b = S.activeBlock;
      if (!b) {
        html += `<div class="info-card"><div class="ic-title">${esc(tr('blocksCardTitle'))}</div>${esc(tr('blocksCard'))}</div>
          <div class="stat-pill">${esc(tr('detectedBlocks'))} ${S.page + 1}: <b>${S.blocks.filter((x) => x.page === S.page).length}</b></div>`;
      } else {
        const w = Math.round(b.rect[2] - b.rect[0]);
        const h = Math.round(b.rect[3] - b.rect[1]);
        html += `<div class="detected-badge">
            <div>${esc(tr('detectedFont'))}: <b>${esc(b.rawFont)}</b></div>
            <div>${esc(tr('sizePt'))}: <b>${b.size} pt</b> · ${esc(tr('pos'))}: <b>(${Math.round(b.rect[0])}, ${Math.round(b.rect[1])})</b> · ${w}×${h} pt</div>
          </div>
          <div class="field-row"><span>${esc(tr('font'))}</span>
            <select id="ebFont">${fontOptionsHtml(b.font)}</select>
          </div>
          <div class="field-row">
            <span>${esc(tr('sizePt'))}</span>
            <input type="number" id="ebSize" value="${b.size}" min="5" max="144" step="0.5" style="max-width:74px" />
            <input type="color" id="ebColor" value="${esc(b.color)}" style="width:32px;height:28px;border:1px solid var(--line);border-radius:6px;padding:1px" />
          </div>
          <div class="field-row" style="justify-content:flex-start;gap:14px">
            <label><input type="checkbox" id="ebBold" ${b.bold ? 'checked' : ''} /> <b>${esc(tr('bold'))}</b></label>
            <label><input type="checkbox" id="ebItalic" ${b.italic ? 'checked' : ''} /> <i>${esc(tr('italic'))}</i></label>
          </div>
          <div class="seg">
            ${['left', 'center', 'right', 'justify'].map((a) => `<button data-ealign="${a}" class="${b.align === a ? 'on' : ''}">${esc(tr(a))}</button>`).join('')}
          </div>
          ${rangeRow(tr('lineHeight'), 'ebLH', b.lineHeight, 0.9, 2.4, 0.05)}
          ${rangeRow(tr('wordGap'), 'ebWS', b.wordSpacing, -3, 15, 0.5)}
          <div class="pos-grid">
            <label>X (pt)<input type="number" id="ebX" value="${Math.round(b.rect[0])}" /></label>
            <label>Y (pt)<input type="number" id="ebY" value="${Math.round(b.rect[1])}" /></label>
            <label>${esc(tr('width'))}<input type="number" id="ebW" value="${w}" min="24" /></label>
          </div>
          <div class="field-row"><span>${esc(tr('layout'))}</span>
            <select id="ebLayout">
              <option value="reflow" ${b.layoutMode === 'reflow' ? 'selected' : ''}>${esc(tr('reflowPage'))}</option>
              <option value="autofit" ${b.layoutMode === 'autofit' ? 'selected' : ''}>${esc(tr('autofitBox'))}</option>
              <option value="free" ${b.layoutMode === 'free' ? 'selected' : ''}>${esc(tr('fixedPos'))}</option>
            </select>
          </div>
          <div class="field-row" style="margin-top:10px">
            <button class="btn primary sm" id="ebApply" style="flex:1">${esc(tr('pApplyEdit'))}</button>
            <button class="btn sm" id="ebCancel">${esc(tr('cancel'))}</button>
          </div>
          <div class="info-card">${esc(tr('blockTip'))}</div>`;
      }
    } else {
      html += `<div class="field-row"><input type="text" id="q" value="${esc(S.searchQuery || '')}" placeholder="${esc(tr('findPh'))}" /></div>
        <div class="field-row" style="justify-content:flex-start;gap:12px;flex-wrap:wrap">
          <label style="display:inline-flex;align-items:center;gap:5px;font-size:12px;cursor:pointer">
            <input type="checkbox" id="qAccents" ${S.searchIgnoreAccents ? 'checked' : ''} /> ${S.lang === 'fr' ? 'Ignorer accents (é = e)' : 'Ignore accents (é = e)'}
          </label>
          <label style="display:inline-flex;align-items:center;gap:5px;font-size:12px;cursor:pointer">
            <input type="checkbox" id="qRegex" ${S.searchRegex ? 'checked' : ''} /> ${esc(tr('regexMatch'))}
          </label>
        </div>
        <div class="hits" id="hits"><div class="empty">${esc(tr('typeToSearch'))}</div></div>
        <div id="replaceBox"></div>`;
    }
  }

  if (t === 'form') {
    const fields = S.doc.fields;
    html = `<h3>${esc(tr('formFields'))}</h3>
      <div class="seg">
        <button data-fmode="fill" class="${S.formMode === 'fill' ? 'on' : ''}">${esc(tr('fill'))} (${fields.length})</button>
        <button data-fmode="create" class="${S.formMode === 'create' ? 'on' : ''}">${esc(tr('create'))}</button>
      </div>`;
    if (S.formMode === 'create') {
      html += `<div class="field-row"><span>${esc(tr('type'))}</span>
          <select id="nfType">
            <option value="text" ${S.newFieldType === 'text' ? 'selected' : ''}>${esc(tr('textField'))}</option>
            <option value="checkbox" ${S.newFieldType === 'checkbox' ? 'selected' : ''}>${esc(tr('checkbox'))}</option>
            <option value="dropdown" ${S.newFieldType === 'dropdown' ? 'selected' : ''}>${esc(tr('dropdown'))}</option>
          </select>
        </div>
        <div class="field-row"><span>${esc(tr('name'))}</span><input type="text" id="nfName" value="${esc(S.newFieldName)}" /></div>
        ${S.newFieldType === 'dropdown' ? `<div class="field-row"><span>${esc(tr('options'))}</span><input type="text" id="nfOpts" value="${esc(S.newFieldOptions)}" placeholder="${esc(tr('commaSep'))}" /></div>` : ''}
        <div class="info-card">${esc(tr('formCreateCard'))}</div>`;
    } else if (!fields.length) {
      html += `<div class="info-card">${esc(tr('formEmptyCard'))}</div>`;
    } else {
      html += `<div style="display:grid;gap:9px">` + fields.map((f) => {
        const v = S.fields[f.name];
        if (f.type === 'CheckBox') {
          return `<label class="field-row" style="justify-content:flex-start;gap:8px">
            <input type="checkbox" data-field="${esc(f.name)}" ${v ? 'checked' : ''} /> ${esc(f.name)}
            <span style="color:var(--muted);font-size:11px">p${f.page + 1}</span></label>`;
        }
        if ((f.type === 'ComboBox' || f.type === 'ListBox') && f.options?.length) {
          return `<label style="display:block;font-size:12px;color:var(--muted)">${esc(f.name)} <span style="opacity:.6">p${f.page + 1}</span>
            <select data-field="${esc(f.name)}" style="width:100%;margin-top:3px;border:1px solid var(--line);border-radius:7px;padding:6px 8px;font:inherit;background:var(--bg-subtle);color:var(--ink)">
              ${f.options.map((o) => `<option value="${esc(o)}" ${o === v ? 'selected' : ''}>${esc(o)}</option>`).join('')}
            </select></label>`;
        }
        return `<label style="display:block;font-size:12px;color:var(--muted)">${esc(f.name)} <span style="opacity:.6">p${f.page + 1}</span>
          <input type="text" data-field="${esc(f.name)}" value="${esc(v)}" style="width:100%;margin-top:3px;border:1px solid var(--line);border-radius:7px;padding:6px 8px;font:inherit;background:var(--bg-subtle);color:var(--ink)" /></label>`;
      }).join('') + `</div>
        <label class="field-row" style="justify-content:flex-start;gap:8px;margin-top:12px">
          <input type="checkbox" id="flatten" /> ${esc(tr('flattenForm'))}</label>
        <button class="btn primary" id="saveFields" style="width:100%;margin-top:4px">${esc(tr('writeForm'))}</button>`;
    }
  }

  if (t === 'crop') {
    html = `<h3>${esc(tr('pCropResize'))}</h3>
      <div class="info-card" style="margin-top:0">${esc(tr('cropCard'))}</div>
      <div class="field-row"><span>${esc(tr('applyTo'))}</span>
        <select id="cropScope"><option value="current">${esc(tr('curPage'))} (${S.page + 1})</option><option value="all">${esc(tr('allPages'))}</option></select>
      </div>
      <button class="btn primary" id="doCrop" style="width:100%;margin-bottom:16px" ${S.cropRect ? '' : 'disabled'}>${esc(tr('applyCrop'))}</button>
      <h4>${esc(tr('normPageSize'))}</h4>
      <div class="field-row"><span>${esc(tr('size'))}</span>
        <select id="resizePreset">
          <option value="a4">A4 (595 × 842 pt)</option>
          <option value="letter">US Letter (612 × 792 pt)</option>
          <option value="legal">US Legal (612 × 1008 pt)</option>
          <option value="a3">A3</option>
          <option value="a5">A5</option>
        </select>
      </div>
      <button class="btn" id="doResize" style="width:100%">${esc(tr('resizeAll'))}</button>`;
  }

  if (t === 'translate') {
    const fr = S.lang === 'fr';
    const langs = S.txConfig?.languages || [
      { code: 'auto', name: 'Auto-detect', nameFr: 'Détection auto' },
      { code: 'en', name: 'English', nameFr: 'Anglais' },
      { code: 'fr', name: 'French', nameFr: 'Français' },
      { code: 'es', name: 'Spanish', nameFr: 'Espagnol' },
      { code: 'de', name: 'German', nameFr: 'Allemand' },
    ];
    const engines = S.txConfig?.engines || [
      { id: 'free', name: 'Free (Built-in)', nameFr: 'Gratuit (intégré)', requiresKey: false },
      { id: 'deepl', name: 'DeepL (API Key)', nameFr: 'DeepL (Clé API)', requiresKey: true },
      { id: 'gemini', name: 'Gemini AI (API Key)', nameFr: 'Gemini AI (Clé API)', requiresKey: true },
      { id: 'openai', name: 'OpenAI (API Key)', nameFr: 'OpenAI (Clé API)', requiresKey: true },
    ];
    const keys = S.txConfig?.keys || {};
    const curEng = engines.find((e) => e.id === S.txEngine) || engines[0];
    const srcOpts = langs.map((l) => `<option value="${esc(l.code)}" ${S.txSource === l.code ? 'selected' : ''}>${esc(fr ? l.nameFr : l.name)}</option>`).join('');
    const tgtOpts = langs.filter((l) => l.code !== 'auto').map((l) => `<option value="${esc(l.code)}" ${S.txTarget === l.code ? 'selected' : ''}>${esc(fr ? l.nameFr : l.name)}</option>`).join('');
    const engOpts = engines.map((e) => `<option value="${esc(e.id)}" ${S.txEngine === e.id ? 'selected' : ''}>${esc(fr ? e.nameFr : e.name)}</option>`).join('');

    html = `<h3>${fr ? 'Traduire le PDF' : 'Translate PDF'}</h3>
      <div class="field-row" style="gap:5px">
        <select id="txSource" style="flex:1">${srcOpts}</select>
        <button class="btn ghost sm" id="txSwap" title="${fr ? 'Inverser' : 'Swap languages'}" style="padding:4px 7px">⇄</button>
        <select id="txTarget" style="flex:1">${tgtOpts}</select>
      </div>
      <div class="field-row">
        <span style="font-size:11.5px;color:var(--muted)">${fr ? 'Moteur' : 'Engine'}</span>
        <select id="txEngine" style="flex:1">${engOpts}</select>
      </div>`;

    if (curEng.requiresKey) {
      const saved = !!keys[curEng.id];
      html += `<div class="info-card ${saved ? 'ok' : ''}" style="margin-bottom:8px">
        <div class="ic-title">${saved ? (fr ? 'Clé API enregistrée localement' : 'API key saved locally') : (fr ? 'Clé API requise' : 'API key required')}</div>
        <div class="field-row" style="margin:6px 0 0;gap:5px">
          <input type="password" id="txApiKey" placeholder="${saved ? '••••••••••••' : (fr ? 'Collez votre clé API…' : 'Paste API key…')}" style="flex:1" />
          <button class="btn sm" id="txSaveKey">${fr ? 'Enreg.' : 'Save'}</button>
        </div>
      </div>`;
    }

    html += `<div class="field-row" style="gap:6px;margin-top:6px">
        <button class="btn primary sm" id="txPageBtn" style="flex:1">${fr ? 'Traduire cette page' : 'Translate Page'}</button>
        <button class="btn sm" id="txDocBtn">${fr ? `Tout (${S.doc.pages.length}p)` : `All (${S.doc.pages.length}p)`}</button>
      </div>
      <div class="info-card" style="margin-top:8px">
        <div class="ic-title">${fr ? 'Traduction qui préserve la mise en page' : 'Layout-preserving translation'}</div>
        ${fr ? 'Cliquez sur n’importe quel paragraphe sur la page pour prévisualiser et ajuster sa traduction, ou traduisez toute la page en un clic (Ctrl+Z pour annuler).' : 'Click any paragraph on the page to preview & tweak its translation, or translate the full page in one click (Ctrl+Z to undo).'}
      </div>`;

    if (S.txBlock) {
      html += `<h4 style="margin-top:10px">${fr ? 'Paragraphe sélectionné' : 'Selected Paragraph'}</h4>
        <div class="hint" style="background:var(--bg-subtle);border:1px solid var(--line);border-radius:8px;padding:7px 9px;max-height:84px;overflow-y:auto;margin-bottom:8px;white-space:pre-wrap">${esc(S.txBlock.text)}</div>
        <div class="field-row">
          <textarea id="txPreviewArea" rows="4" style="width:100%" placeholder="${fr ? 'Traduction en cours…' : 'Translating…'}">${esc(S.txPreview)}</textarea>
        </div>
        <div class="field-row" style="gap:6px">
          <button class="btn primary sm" id="txApplyBlock" style="flex:1">${fr ? 'Appliquer au PDF' : 'Apply to PDF'}</button>
          <button class="btn ghost sm" id="txRePreview">${fr ? 'Retraduire' : 'Retry'}</button>
        </div>`;
    }
  }

  if (t === 'tools') {
    const m = S.doc.metadata || {};
    html = `<h3>${esc(tr('pDocTools'))}</h3>
      <details class="tool-section" open>
        <summary>${esc(tr('pWatermark'))}</summary>
        <div class="field-row"><input type="text" id="wmText" placeholder="CONFIDENTIAL" value="CONFIDENTIAL" /></div>
        <div class="field-row"><span>${esc(tr('opacity'))}</span><input type="number" id="wmOp" value="0.22" min="0.05" max="1" step="0.05" /></div>
        <div class="field-row"><span>${esc(tr('angleDeg'))}</span><input type="number" id="wmAngle" value="45" min="-180" max="180" /></div>
        <div class="field-row"><span>${esc(tr('pages'))}</span><input type="text" id="wmPages" value="all" placeholder="all / 1-3, 5" /></div>
        <button class="btn primary sm" id="doWatermark" style="width:100%">${esc(tr('applyWm'))}</button>
      </details>

      <details class="tool-section">
        <summary>${esc(tr('pHeadersFooters'))}</summary>
        <div class="token-chips"><code>{n}</code><code>{total}</code><code>{bates}</code><code>{date}</code></div>
        <div class="field-row"><input type="text" id="hfTopC" placeholder="${esc(tr('hdrCenter'))}" /></div>
        <div class="field-row"><input type="text" id="hfBotL" placeholder="${esc(tr('ftrLeft'))}" /></div>
        <div class="field-row"><input type="text" id="hfBotC" placeholder="${esc(tr('ftrCenter'))}" value="Page {n} / {total}" /></div>
        <div class="field-row"><input type="text" id="hfBotR" placeholder="${esc(tr('ftrRight'))}" /></div>
        <button class="btn primary sm" id="doHeaders" style="width:100%">${esc(tr('applyHdrs'))}</button>
      </details>

      <details class="tool-section">
        <summary>${esc(tr('pSplitExtract'))}</summary>
        <div class="field-row"><span>${esc(tr('range'))}</span><input type="text" id="splitRange" value="1-${S.doc.pages.length}" placeholder="1-3, 5" /></div>
        <div class="field-row"><span>${esc(tr('output'))}</span>
          <select id="splitMode">
            <option value="single">${esc(tr('singlePdf'))}</option>
            <option value="zip">${esc(tr('zipPdfs'))}</option>
          </select>
        </div>
        <button class="btn primary sm" id="doSplit" style="width:100%">${esc(tr('extractDl'))}</button>
      </details>

      <details class="tool-section">
        <summary>${esc(tr('pCompress'))}</summary>
        <div class="field-row"><span>${esc(tr('quality'))}</span>
          <select id="compPreset">
            <option value="screen">${esc(tr('qScreen'))}</option>
            <option value="ebook" selected>${esc(tr('qEbook'))}</option>
            <option value="print">${esc(tr('qPrint'))}</option>
          </select>
        </div>
        <button class="btn primary sm" id="doCompress" style="width:100%">${esc(tr('compressBtn'))}</button>
      </details>

      <details class="tool-section">
        <summary>${esc(tr('pProtect'))}</summary>
        <div class="field-row"><input type="password" id="protUser" placeholder="${esc(tr('userPwPh'))}" /></div>
        <div class="field-row"><input type="password" id="protOwner" placeholder="${esc(tr('ownerPwPh'))}" /></div>
        <label class="field-row" style="justify-content:flex-start;gap:8px"><input type="checkbox" id="protPrint" checked /> ${esc(tr('allowPrint'))}</label>
        <label class="field-row" style="justify-content:flex-start;gap:8px"><input type="checkbox" id="protCopy" checked /> ${esc(tr('allowCopy'))}</label>
        <label class="field-row" style="justify-content:flex-start;gap:8px"><input type="checkbox" id="protMod" /> ${esc(tr('allowMod'))}</label>
        <button class="btn primary sm" id="doProtect" style="width:100%">${esc(tr('dlEnc'))}</button>
      </details>

      <details class="tool-section">
        <summary>${esc(tr('pMetadata'))}</summary>
        <div class="field-row"><span>${esc(tr('title'))}</span><input type="text" id="metaTitle" value="${esc(m.title)}" /></div>
        <div class="field-row"><span>${esc(tr('author'))}</span><input type="text" id="metaAuthor" value="${esc(m.author)}" /></div>
        <div class="field-row"><span>${esc(tr('subject'))}</span><input type="text" id="metaSubject" value="${esc(m.subject)}" /></div>
        <div class="field-row"><span>${esc(tr('keywords'))}</span><input type="text" id="metaKeywords" value="${esc(m.keywords)}" /></div>
        <div class="field-row">
          <button class="btn sm primary" id="doMetaSave" style="flex:1">${esc(tr('saveMeta'))}</button>
          <button class="btn sm danger" id="doMetaStrip">${esc(tr('stripAll'))}</button>
        </div>
      </details>

      <details class="tool-section">
        <summary>${esc(tr('pExport'))}</summary>
        <div class="stamp-grid">
          <button class="btn sm" data-exp="png">PNG (ZIP)</button>
          <button class="btn sm" data-exp="jpg">JPG (ZIP)</button>
          <button class="btn sm" data-exp="txt">${esc(tr('plainText'))}</button>
          <button class="btn sm" data-exp="md">Markdown</button>
        </div>
      </details>

      <details class="tool-section">
        <summary>${esc(tr('pOcr'))}</summary>
        <div class="field-row"><span>${esc(tr('lang'))}</span><input type="text" id="ocrLang" value="${S.lang === 'fr' ? 'fra' : 'eng'}" /></div>
        <button class="btn sm primary" id="doOcr" style="width:100%">${esc(tr('runOcr'))}</button>
      </details>`;
  }

  p.innerHTML = html;
  initSegPills();
  bindPanel(t);
}

function swatch(color, current, key, title = color) {
  return `<button class="swatch${color === current ? ' on' : ''}" data-color="${color}" data-key="${key}" style="background:${color}" title="${esc(title)}"></button>`;
}

function rangeRow(label, id, value, min, max, step) {
  return `<div class="field-row"><span>${label}</span>
    <input type="range" id="${id}" min="${min}" max="${max}" step="${step}" value="${value}" style="flex:1" />
    <span id="${id}Val" style="width:30px;text-align:right;color:#6b7280">${value}</span></div>`;
}

function bindPanel(t) {
  document.querySelectorAll('.swatch').forEach((b) => {
    b.onclick = () => {
      S.color[b.dataset.key] = b.dataset.color;
      if (b.dataset.key === 'text' && S.selectedIdx >= 0 && S.pending[S.selectedIdx]?.type === 'text') {
        S.pending[S.selectedIdx].color = b.dataset.color;
      }
      renderPanel();
      drawOverlay();
    };
  });
  const onRange = (id, fn) => {
    const r = document.getElementById(id);
    if (!r) return;
    r.oninput = () => { fn(parseFloat(r.value)); const v = document.getElementById(id + 'Val'); if (v) v.textContent = r.value; };
  };
  onRange('inkWidth', (v) => (S.width = v));
  onRange('shapeWidth', (v) => (S.width = v));
  onRange('fontSize', (v) => {
    S.size = v;
    if (S.selectedIdx >= 0 && S.pending[S.selectedIdx]?.type === 'text') {
      S.pending[S.selectedIdx].size = v;
      drawOverlay();
    }
  });
  onRange('textAngle', (v) => {
    S.textAngle = v;
    if (S.selectedIdx >= 0 && S.pending[S.selectedIdx]?.type === 'text') {
      S.pending[S.selectedIdx].angle = v;
      drawOverlay();
    }
  });
  onRange('opRange', (v) => (S.opacity = v));
  onRange('hlOpRange', (v) => (S.hlOpacity = v));

  const nat = $('#nativeAnnot');
  if (nat) nat.onchange = () => (S.nativeAnnot = nat.checked);

  if (t === 'select') {
    document.querySelectorAll('[data-selmode]').forEach((b) => {
      b.onclick = () => {
        S.selectMode = b.dataset.selmode;
        if (S.selectMode !== 'items') S.selectedIdx = -1;
        $('#overlay').style.cursor = S.selectMode === 'text' ? 'text' : 'grab';
        updateTextLayerMode();
        renderPanel();
        drawOverlay();
      };
    });
    const del = $('#delSelected');
    if (del) del.onclick = () => {
      if (S.selectedIdx >= 0) {
        S.pending.splice(S.selectedIdx, 1);
        S.selectedIdx = -1;
        markDirty();
        drawOverlay();
        renderPanel();
      }
    };
  }

  if (t === 'shape') {
    document.querySelectorAll('[data-shape]').forEach((b) => {
      b.onclick = () => { S.shapeKind = b.dataset.shape; renderPanel(); };
    });
    const fs = $('#fillSelect');
    if (fs) fs.onchange = () => (S.color.fill = fs.value);
  }

  if (t === 'text') {
    const sel = S.selectedIdx >= 0 && S.pending[S.selectedIdx]?.type === 'text' ? S.pending[S.selectedIdx] : null;
    document.querySelectorAll('[data-tmode]').forEach((b) => {
      b.onclick = () => { S.textMode = b.dataset.tmode; renderPanel(); };
    });
    document.querySelectorAll('[data-ttf]').forEach((b) => {
      b.onclick = () => {
        S.textTransform = b.dataset.ttf;
        if (sel) { sel.transform = b.dataset.ttf; drawOverlay(); }
        renderPanel();
      };
    });
    const ff = $('#fontFam'); if (ff) ff.onchange = () => { S.font = ff.value; if (sel) { sel.font = ff.value; drawOverlay(); } };
    const fb = $('#fontBold'); if (fb) fb.onchange = () => { S.bold = fb.checked; if (sel) { sel.bold = fb.checked; drawOverlay(); } };
    const fi = $('#fontItalic'); if (fi) fi.onchange = () => { S.italic = fi.checked; if (sel) { sel.italic = fi.checked; drawOverlay(); } };
    if (sel) {
      const tx = $('#txX'), ty = $('#txY'), tw = $('#txW');
      if (tx) tx.oninput = () => { const dx = (parseFloat(tx.value) || 0) - sel.rect[0]; sel.rect[0] += dx; sel.rect[2] += dx; drawOverlay(); };
      if (ty) ty.oninput = () => { const dy = (parseFloat(ty.value) || 0) - sel.rect[1]; sel.rect[1] += dy; sel.rect[3] += dy; drawOverlay(); };
      if (tw) tw.oninput = () => { sel.rect[2] = sel.rect[0] + Math.max(24, parseFloat(tw.value) || 100); drawOverlay(); };
    }
  }

  if (t === 'stamp') {
    document.querySelectorAll('.stamp-btn').forEach((b) => {
      b.onclick = () => {
        S.stampImg = null;
        S.stampText = b.dataset.stext;
        S.stampColor = b.dataset.scol;
        renderPanel();
      };
    });
    const cs = $('#customStamp');
    if (cs) cs.oninput = () => { S.stampImg = null; S.stampText = cs.value; };
    const up = $('#imgUpload');
    if (up) up.onchange = () => {
      const f = up.files[0];
      if (!f) return;
      const rd = new FileReader();
      rd.onload = () => {
        S.stampImg = rd.result;
        S.images[rd.result] = new Image();
        S.images[rd.result].src = rd.result;
        renderPanel();
        toast('Image ready — click on the page to place');
      };
      rd.readAsDataURL(f);
    };
  }

  if (t === 'sign') {
    const pad = $('#sigPad');
    if (pad) setupPad(pad);
    const clear = $('#sigClear');
    if (clear) clear.onclick = () => pad.getContext('2d').clearRect(0, 0, pad.width, pad.height);
    const use = $('#sigUse');
    if (use) use.onclick = () => {
      const data = trimCanvas(pad);
      if (!data) { toast('Pad is empty — draw your signature first', 'err'); return; }
      S.sig = data;
      S.images[data] = new Image();
      S.images[data].src = data;
      renderPanel();
      toast('Signature ready — click on the page to place it');
    };
    const file = $('#sigFile');
    if (file) file.onchange = () => {
      const f = file.files[0];
      if (!f) return;
      const rd = new FileReader();
      rd.onload = () => {
        S.sig = rd.result;
        S.images[rd.result] = new Image();
        S.images[rd.result].src = rd.result;
        renderPanel();
        toast('Signature loaded — click on the page');
      };
      rd.readAsDataURL(f);
    };
  }

  if (t === 'edit') {
    document.querySelectorAll('[data-emode]').forEach((btn) => {
      btn.onclick = () => {
        S.editMode = btn.dataset.emode;
        S.activeBlock = null;
        S.activeWord = null;
        closeTextEditor();
        if (S.editMode === 'words') loadPageWords(S.page);
        else if (S.editMode === 'blocks') loadPageBlocks(S.page);
        renderPanel();
        drawOverlay();
      };
    });
    if (S.editMode === 'words' && S.activeWord) {
      const w = S.activeWord;
      const sync = () => { syncWordWysiwygStyle(w); drawOverlay(); };
      const ewt = $('#ewText');
      if (ewt) {
        ewt.oninput = (e) => {
          w.text = e.target.value;
          const inp = $('#textInput');
          if (inp && inp.value !== w.text) inp.value = w.text;
          sync();
        };
        ewt.onkeydown = (e) => { if (e.key === 'Enter') { e.preventDefault(); applyWordEdit(); } };
      }
      $('#ewFont').onchange = (e) => { w.font = e.target.value; w.rawFont = ''; sync(); };
      $('#ewSize').oninput = (e) => { w.size = parseFloat(e.target.value) || 11; sync(); };
      $('#ewColor').oninput = (e) => { w.color = e.target.value; sync(); };
      $('#ewBold').onchange = (e) => { w.bold = e.target.checked; sync(); };
      $('#ewItalic').onchange = (e) => { w.italic = e.target.checked; sync(); };
      onRange('ewWS', (v) => (w.wordSpacing = v));
      $('#ewApply').onclick = () => applyWordEdit();
      $('#ewDelete').onclick = () => applyWordEdit('');
    } else if (S.editMode === 'blocks' && S.activeBlock) {
      const b = S.activeBlock;
      const sync = () => { syncWysiwygStyle(b); drawOverlay(); };
      $('#ebFont').onchange = (e) => { b.font = e.target.value; b.rawFont = ''; sync(); };
      $('#ebSize').oninput = (e) => { b.size = parseFloat(e.target.value) || 11; sync(); };
      $('#ebColor').oninput = (e) => { b.color = e.target.value; sync(); };
      $('#ebBold').onchange = (e) => { b.bold = e.target.checked; sync(); };
      $('#ebItalic').onchange = (e) => { b.italic = e.target.checked; sync(); };
      document.querySelectorAll('[data-ealign]').forEach((btn) => {
        btn.onclick = () => { b.align = btn.dataset.ealign; renderPanel(); sync(); };
      });
      onRange('ebLH', (v) => { b.lineHeight = v; sync(); });
      onRange('ebWS', (v) => { b.wordSpacing = v; sync(); });
      $('#ebX').oninput = (e) => {
        const dx = (parseFloat(e.target.value) || 0) - b.rect[0];
        b.rect[0] += dx; b.rect[2] += dx; sync();
      };
      $('#ebY').oninput = (e) => {
        const dy = (parseFloat(e.target.value) || 0) - b.rect[1];
        b.rect[1] += dy; b.rect[3] += dy; sync();
      };
      $('#ebW').oninput = (e) => {
        b.rect[2] = b.rect[0] + Math.max(24, parseFloat(e.target.value) || 100); sync();
      };
      $('#ebLayout').onchange = (e) => { b.layoutMode = e.target.value; };
      $('#ebApply').onclick = applyBlockEdit;
      $('#ebCancel').onclick = () => { S.activeBlock = null; closeTextEditor(); renderPanel(); drawOverlay(); };
    } else if (S.editMode === 'find') {
      const q = $('#q');
      const qr = $('#qRegex');
      const qa = $('#qAccents');
      let timer;
      q.oninput = () => { S.searchQuery = q.value; clearTimeout(timer); timer = setTimeout(() => runSearch(q.value), 220); };
      qr.onchange = () => { S.searchRegex = qr.checked; if (q.value) runSearch(q.value); };
      if (qa) qa.onchange = () => { S.searchIgnoreAccents = qa.checked; if (q.value) runSearch(q.value); };
      q.focus();
      renderHits();
      renderReplaceBox();
    }
  }

  if (t === 'form') {
    document.querySelectorAll('[data-fmode]').forEach((b) => {
      b.onclick = () => {
        S.formMode = b.dataset.fmode;
        $('#overlay').style.cursor = S.formMode === 'create' ? 'crosshair' : 'pointer';
        renderPanel();
      };
    });
    const nft = $('#nfType'); if (nft) nft.onchange = () => { S.newFieldType = nft.value; renderPanel(); };
    const nfn = $('#nfName'); if (nfn) nfn.oninput = () => (S.newFieldName = nfn.value);
    const nfo = $('#nfOpts'); if (nfo) nfo.oninput = () => (S.newFieldOptions = nfo.value);
    document.querySelectorAll('[data-field]').forEach((input) => {
      input.onchange = () => {
        const name = input.dataset.field;
        S.fields[name] = input.type === 'checkbox' ? input.checked : input.value;
      };
    });
    const save = $('#saveFields');
    if (save) save.onclick = saveFields;
  }

  if (t === 'crop') {
    const dc = $('#doCrop');
    if (dc) dc.onclick = async () => {
      if (!S.cropRect) return;
      const pages = $('#cropScope').value === 'all' ? 'all' : [S.page];
      await mutateJson(`/api/docs/${S.doc.id}/crop`, { rect: S.cropRect, pages }, 'Cropped pages');
      S.cropRect = null;
    };
    const dr = $('#doResize');
    if (dr) dr.onclick = async () => {
      await mutateJson(`/api/docs/${S.doc.id}/resize`, { preset: $('#resizePreset').value, pages: 'all' }, 'Resized pages');
    };
  }

  if (t === 'translate') {
    $('#txSource').onchange = (e) => { S.txSource = e.target.value; if (S.txBlock) previewTranslateBlock(S.txBlock); };
    $('#txTarget').onchange = (e) => { S.txTarget = e.target.value; if (S.txBlock) previewTranslateBlock(S.txBlock); };
    $('#txEngine').onchange = (e) => { S.txEngine = e.target.value; renderPanel(); if (S.txBlock) previewTranslateBlock(S.txBlock); };
    $('#txSwap').onclick = () => {
      if (S.txSource === 'auto') { S.txSource = S.txTarget; S.txTarget = S.txTarget === 'en' ? 'fr' : 'en'; }
      else { const tmp = S.txSource; S.txSource = S.txTarget; S.txTarget = tmp; }
      renderPanel();
      if (S.txBlock) previewTranslateBlock(S.txBlock);
    };
    $('#txSaveKey')?.addEventListener('click', async () => {
      const apiKey = ($('#txApiKey')?.value || '').trim();
      const res = await api('/api/translate/config', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ engine: S.txEngine, apiKey }),
      });
      if (S.txConfig) S.txConfig.keys = res.keys;
      toast(S.lang === 'fr' ? 'Clé API enregistrée' : 'API key saved');
      renderPanel();
    });
    $('#txPageBtn').onclick = () => runPdfTranslate('page');
    $('#txDocBtn').onclick = () => runPdfTranslate('document');
    $('#txApplyBlock')?.addEventListener('click', () => runPdfTranslate('block'));
    $('#txRePreview')?.addEventListener('click', () => { if (S.txBlock) previewTranslateBlock(S.txBlock); });
    $('#txPreviewArea')?.addEventListener('input', (e) => { S.txPreview = e.target.value; });
  }

  if (t === 'tools') {
    $('#doWatermark').onclick = () => mutateJson(`/api/docs/${S.doc.id}/watermark`, {
      text: $('#wmText').value,
      opacity: parseFloat($('#wmOp').value) || 0.22,
      angle: parseFloat($('#wmAngle').value) || 45,
      pages: $('#wmPages').value || 'all',
    }, 'Watermark applied');

    $('#doHeaders').onclick = () => mutateJson(`/api/docs/${S.doc.id}/headers`, {
      headerCenter: $('#hfTopC').value,
      footerLeft: $('#hfBotL').value,
      footerCenter: $('#hfBotC').value,
      footerRight: $('#hfBotR').value,
    }, 'Headers & footers applied');

    $('#doSplit').onclick = async () => {
      busy(true);
      try {
        const res = await api(`/api/docs/${S.doc.id}/split`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ pages: $('#splitRange').value, mode: $('#splitMode').value }),
        });
        await downloadBlobResponse(res, 'extracted.pdf');
        toast('Extracted pages downloaded');
      } catch (e) { toast(e.message, 'err'); } finally { busy(false); }
    };

    $('#doCompress').onclick = async () => {
      busy(true);
      try {
        const res = await api(`/api/docs/${S.doc.id}/compress`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ preset: $('#compPreset').value }),
        });
        adopt(res.info);
        const pct = res.beforeBytes ? Math.round((1 - res.afterBytes / res.beforeBytes) * 100) : 0;
        toast(`Compressed: ${fmtBytes(res.beforeBytes)} → ${fmtBytes(res.afterBytes)} (${pct >= 0 ? '-' + pct : '+' + Math.abs(pct)}%)`);
      } catch (e) { toast(e.message, 'err'); } finally { busy(false); }
    };

    $('#doProtect').onclick = async () => {
      busy(true);
      try {
        const res = await api(`/api/docs/${S.doc.id}/protect`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            userPassword: $('#protUser').value,
            ownerPassword: $('#protOwner').value,
            allowPrint: $('#protPrint').checked,
            allowCopy: $('#protCopy').checked,
            allowModify: $('#protMod').checked,
          }),
        });
        await downloadBlobResponse(res, 'protected.pdf');
        toast('Encrypted PDF downloaded');
      } catch (e) { toast(e.message, 'err'); } finally { busy(false); }
    };

    $('#doMetaSave').onclick = () => mutateJson(`/api/docs/${S.doc.id}/metadata`, {
      title: $('#metaTitle').value,
      author: $('#metaAuthor').value,
      subject: $('#metaSubject').value,
      keywords: $('#metaKeywords').value,
      strip: false,
    }, 'Metadata updated');

    $('#doMetaStrip').onclick = () => mutateJson(`/api/docs/${S.doc.id}/metadata`, { strip: true }, 'Metadata stripped');

    document.querySelectorAll('[data-exp]').forEach((b) => {
      b.onclick = () => {
        const fmt = b.dataset.exp;
        const ext = (fmt === 'png' || fmt === 'jpg') ? 'zip' : fmt;
        downloadFromUrl(`/api/docs/${S.doc.id}/export?fmt=${fmt}`, `export.${ext}`);
      };
    });

    $('#doOcr').onclick = async () => {
      busy(true);
      try {
        const res = await api(`/api/docs/${S.doc.id}/ocr`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ language: $('#ocrLang').value || 'eng' }),
        });
        adopt(res.info);
        toast(`OCR completed on ${res.processed} page(s)`);
      } catch (e) { toast(e.message, 'err'); } finally { busy(false); }
    };
  }
}

async function mutateJson(url, body, okMsg) {
  busy(true);
  try {
    const info = await api(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
    adopt(info);
    toast(okMsg);
  } catch (e) { toast(e.message, 'err'); } finally { busy(false); }
}

/* ------------------------------------------------------------- signature -- */
function setupPad(pad) {
  const ctx = pad.getContext('2d');
  ctx.lineWidth = 3.2;
  ctx.lineCap = 'round';
  ctx.lineJoin = 'round';
  ctx.strokeStyle = '#111318';
  let drawing = false;
  const pos = (e) => {
    const r = pad.getBoundingClientRect();
    return { x: (e.clientX - r.left) * (pad.width / r.width), y: (e.clientY - r.top) * (pad.height / r.height) };
  };
  pad.onpointerdown = (e) => {
    drawing = true;
    pad.setPointerCapture(e.pointerId);
    const p = pos(e);
    ctx.beginPath();
    ctx.moveTo(p.x, p.y);
  };
  pad.onpointermove = (e) => {
    if (!drawing) return;
    const p = pos(e);
    ctx.lineTo(p.x, p.y);
    ctx.stroke();
  };
  pad.onpointerup = () => (drawing = false);
}

function trimCanvas(pad) {
  const ctx = pad.getContext('2d');
  const { data, width, height } = ctx.getImageData(0, 0, pad.width, pad.height);
  let minX = width, minY = height, maxX = 0, maxY = 0, found = false;
  for (let y = 0; y < height; y++) {
    for (let x = 0; x < width; x++) {
      if (data[(y * width + x) * 4 + 3] > 8) {
        found = true;
        if (x < minX) minX = x; if (x > maxX) maxX = x;
        if (y < minY) minY = y; if (y > maxY) maxY = y;
      }
    }
  }
  if (!found) return null;
  const pad2 = 6;
  minX = Math.max(0, minX - pad2); minY = Math.max(0, minY - pad2);
  maxX = Math.min(width - 1, maxX + pad2); maxY = Math.min(height - 1, maxY + pad2);
  const out = document.createElement('canvas');
  out.width = maxX - minX + 1;
  out.height = maxY - minY + 1;
  out.getContext('2d').drawImage(pad, minX, minY, out.width, out.height, 0, 0, out.width, out.height);
  return out.toDataURL('image/png');
}

/* ---------------------------------------------------------------- search -- */
async function runSearch(query) {
  S.searchQuery = query || '';
  S.hits = [];
  S.activeHit = null;
  if (!query || !query.trim()) { renderHits(); renderReplaceBox(); drawOverlay(); return; }
  try {
    const res = await api(`/api/docs/${S.doc.id}/find`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ query, regex: S.searchRegex, ignoreAccents: S.searchIgnoreAccents }),
    });
    S.hits = res.hits;
    if (S.hits.length) S.activeHit = S.hits[0];
    renderHits();
    renderReplaceBox();
    drawOverlay();
  } catch (e) { toast(e.message, 'err'); }
}

function renderHits() {
  const box = $('#hits');
  if (!box) return;
  if (!S.hits.length) {
    box.innerHTML = `<div class="empty">${$('#q')?.value ? 'No matches.' : 'Type to search this document.'}</div>`;
    return;
  }
  box.innerHTML = S.hits.slice(0, 100).map((h, i) =>
    `<button class="hit${S.activeHit === h ? ' on' : ''}" data-i="${i}">
      <span>${esc(h.text)}</span><span class="pg">p${h.page + 1}</span></button>`).join('');
  box.querySelectorAll('.hit').forEach((b) => {
    b.onclick = () => {
      const h = S.hits[+b.dataset.i];
      S.activeHit = h;
      if (h.page !== S.page) showPage(h.page, { force: true });
      renderHits();
      renderReplaceBox();
      drawOverlay();
    };
  });
}

function renderReplaceBox() {
  const box = $('#replaceBox');
  if (!box) return;
  const fr = S.lang === 'fr';
  if (!S.activeHit) {
    box.innerHTML = S.hits.length
      ? `<p class="hint">${fr ? `<b>${S.hits.length}</b> résultat(s) trouvé(s). Sélectionnez-en un ci-dessus pour le modifier.` : `Found <b>${S.hits.length}</b> match(es). Pick one above to edit in place.`}</p>`
      : `<p class="hint">${fr ? 'Sélectionnez un résultat ci-dessus (ou cliquez dessus sur la page) pour le modifier sur place.' : 'Pick a match above (or click it on the page) to edit in place.'}</p>`;
    return;
  }
  const h = S.activeHit;
  const styleState = {
    font: h.font || 'helv',
    bold: !!h.bold,
    italic: !!h.italic,
    size: h.size || 11,
    color: h.color || '#111318',
    overrideStyle: false,
  };
  box.innerHTML = `<h4 style="margin-top:4px">${fr ? 'Modifier' : 'Edit'} “${esc(h.text)}” (p${h.page + 1})</h4>
    <div class="field-row"><input type="text" id="repl" value="${esc(h.text)}" /></div>
    <div class="field-row">
      <select id="replFont" style="flex:1">${fontOptionsHtml(styleState.font)}</select>
      <input type="number" id="replSize" min="5" max="96" step="0.5" value="${styleState.size}" style="width:62px" title="${fr ? 'Taille (pt)' : 'Font size (pt)'}" />
    </div>
    <div class="field-row" style="gap:6px">
      <button type="button" class="btn sm ${styleState.bold ? 'primary' : 'ghost'}" id="replBold" style="font-weight:700;min-width:32px">B</button>
      <button type="button" class="btn sm ${styleState.italic ? 'primary' : 'ghost'}" id="replItalic" style="font-style:italic;min-width:32px">I</button>
      <input type="color" id="replColor" value="${esc(styleState.color)}" style="width:32px;height:28px;padding:1px;border-radius:6px" />
      <span class="hint" style="margin:0;font-size:11px;flex:1;text-align:right">${esc(h.rawFont || styleState.font)}</span>
    </div>
    <div class="field-row">
      <button class="btn primary sm" id="doReplace" style="flex:1">${fr ? 'Remplacer' : 'Replace this'}</button>
      <button class="btn sm" id="doReplaceAll">${fr ? `Tout (${S.hits.length})` : `Replace all (${S.hits.length})`}</button>
    </div>
    <p class="hint" style="margin-top:4px">${fr ? 'Remplacement réel sur place avec ajustement automatique de la ligne (Ctrl+Z pour annuler).' : 'True in-place replacement with automatic line reflow & table protection (Ctrl+Z to undo).'}</p>`;

  $('#replFont').onchange = (e) => { styleState.font = e.target.value; styleState.overrideStyle = true; };
  $('#replSize').onchange = (e) => { styleState.size = Math.max(5, Math.min(96, parseFloat(e.target.value) || h.size)); styleState.overrideStyle = true; };
  $('#replColor').onchange = (e) => { styleState.color = e.target.value; styleState.overrideStyle = true; };
  $('#replBold').onclick = (e) => { styleState.bold = !styleState.bold; styleState.overrideStyle = true; e.currentTarget.classList.toggle('primary', styleState.bold); e.currentTarget.classList.toggle('ghost', !styleState.bold); };
  $('#replItalic').onclick = (e) => { styleState.italic = !styleState.italic; styleState.overrideStyle = true; e.currentTarget.classList.toggle('primary', styleState.italic); e.currentTarget.classList.toggle('ghost', !styleState.italic); };

  async function applyReplace(targetMatches) {
    const replacement = $('#repl').value;
    busy(true);
    try {
      const body = { matches: targetMatches, replacement };
      if (styleState.overrideStyle) {
        body.font = styleState.font;
        body.bold = styleState.bold;
        body.italic = styleState.italic;
        body.size = styleState.size;
        body.color = styleState.color;
      }
      const res = await api(`/api/docs/${S.doc.id}/replace-text`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      });
      adopt(res.info);
      const count = res.result?.replaced ?? targetMatches.length;
      toast(fr ? `${count} remplacement(s) appliqué(s)` : `Replaced ${count} match(es) in place`);
      const qVal = $('#q')?.value || S.searchQuery;
      if (qVal && qVal.trim()) await runSearch(qVal);
      else { S.hits = []; S.activeHit = null; renderHits(); renderReplaceBox(); drawOverlay(); }
    } catch (e) { toast(e.message, 'err'); } finally { busy(false); }
  }

  $('#doReplace').onclick = () => applyReplace([h]);
  $('#doReplaceAll').onclick = () => applyReplace(S.hits);
  $('#repl').onkeydown = (e) => {
    if (e.key === 'Enter') { e.preventDefault(); applyReplace([h]); }
  };
}

/* ---------------------------------------------------------- forms / save -- */
async function saveFields() {
  try {
    busy(true);
    const res = await api(`/api/docs/${S.doc.id}/fields`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ values: S.fields, flatten: !!$('#flatten')?.checked }),
    });
    adopt(res.info);
    toast(`Wrote ${res.filled} field${res.filled === 1 ? '' : 's'}`);
  } catch (e) { toast(e.message, 'err'); } finally { busy(false); }
}

async function savePending() {
  if (!S.pending.length) return;
  busy(true);
  try {
    const res = await api(`/api/docs/${S.doc.id}/apply`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ items: S.pending }),
    });
    S.pending = [];
    S.selectedIdx = -1;
    S.hits = [];
    S.activeHit = null;
    adopt(res.info);
    const st = res.stats || {};
    const parts = [];
    if (st.annotations) parts.push(`${st.annotations} mark(s)`);
    if (st.texts) parts.push(`${st.texts} text`);
    if (st.images) parts.push(`${st.images} image(s)`);
    if (st.fields) parts.push(`${st.fields} field(s)`);
    if (st.redactions) parts.push(`${st.redactions} redaction(s)`);
    toast(`Saved${parts.length ? ' · ' + parts.join(', ') : ''}`);
  } catch (e) { toast(e.message, 'err'); } finally { busy(false); markDirty(); }
}

async function undo() {
  if (!S.doc) return;
  if (S.pending.length) {
    S.pending.pop();
    S.selectedIdx = -1;
    markDirty();
    drawOverlay();
    toast('Removed last pending item');
    return;
  }
  if (!S.doc.canUndo) return;
  try {
    busy(true);
    const info = await api(`/api/docs/${S.doc.id}/undo`, { method: 'POST' });
    adopt(info);
    toast('Undid last change');
  } catch (e) { toast(e.message, 'err'); } finally { busy(false); }
}

async function redo() {
  if (!S.doc || !S.doc.canRedo) return;
  try {
    busy(true);
    const info = await api(`/api/docs/${S.doc.id}/redo`, { method: 'POST' });
    adopt(info);
    toast('Redid change');
  } catch (e) { toast(e.message, 'err'); } finally { busy(false); }
}

/* ---------------------------------------------------------- pages & outline -- */
let thumbKey = '';
let thumbObserver = null;

function updateThumbActive() {
  let activeEl = null;
  document.querySelectorAll('.thumb').forEach((t) => {
    const on = +t.dataset.orig === S.page;
    t.classList.toggle('on', on);
    if (on) activeEl = t;
  });
  if (activeEl) activeEl.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
}

function renderToc() {
  const box = $('#tocList');
  if (!box || !S.doc) return;
  const toc = S.doc.toc || [];
  if (!toc.length) {
    box.innerHTML = `<div class="empty" style="padding:8px">${esc(tr('pNoOutline'))}</div>`;
    return;
  }
  box.innerHTML = toc.map((it) => `
    <button class="toc-item" data-page="${it.page}" style="padding-left:${8 + (it.level - 1) * 12}px">
      <span>${esc(it.title)}</span><span class="pg">${it.page + 1}</span>
    </button>`).join('');
  box.querySelectorAll('.toc-item').forEach((b) => {
    b.onclick = () => {
      S.viewMode = 'single';
      $('#viewModeBtn').textContent = tr('scroll');
      $('#viewModeBtn').classList.remove('on');
      showPage(+b.dataset.page, { force: true });
    };
  });
}

function renderThumbs() {
  if (!S.doc) return;
  const box = $('#thumbs');
  const staged = S.order.join(',') !== [...Array(S.doc.pages.length).keys()].join(',')
    || Object.values(S.rots).some((r) => r % 360 !== 0);
  $('#applyPages').disabled = !staged;

  const key = [S.doc.id, S.doc.version, S.order.join(','), Object.entries(S.rots).join(',')].join('|');
  if (key === thumbKey) { updateThumbActive(); return; }
  thumbKey = key;
  if (thumbObserver) { thumbObserver.disconnect(); thumbObserver = null; }
  box.innerHTML = '';

  thumbObserver = new IntersectionObserver((entries) => {
    entries.forEach((entry) => {
      if (!entry.isIntersecting) return;
      const img = entry.target.querySelector('img[data-src]');
      if (img) {
        img.src = img.dataset.src;
        img.removeAttribute('data-src');
      }
      thumbObserver.unobserve(entry.target);
    });
  }, { root: box, rootMargin: '320px 0px' });

  S.order.forEach((orig, pos) => {
    const meta = S.doc.pages[orig];
    const deg = ((S.rots[orig] || 0) % 360 + 360) % 360;
    const rotated = deg % 180 !== 0;
    const t = el('div', 'thumb' + (orig === S.page ? ' on' : ''));
    t.draggable = true;
    t.dataset.pos = pos;
    t.dataset.orig = orig;
    const scale = rotated ? (meta.width / meta.height) : 1;
    const ratio = rotated ? (meta.height / meta.width) : (meta.width / meta.height);
    const src = `/api/docs/${S.doc.id}/pages/${orig}.png?s=0.6&v=${S.doc.version}`;
    const eager = pos < 8;
    t.innerHTML = `<div class="thumb-frame" style="aspect-ratio:${ratio.toFixed(4)}">
        <img ${eager ? `src="${src}"` : `data-src="${src}"`} alt="Page ${pos + 1}"
             style="width:100%;height:auto;position:absolute;left:50%;top:50%;transform:translate(-50%,-50%) rotate(${deg}deg) scale(${scale});transform-origin:center" />
      </div>
      <span class="no">${pos + 1}</span>
      <span class="mini">
        <button data-act="rot" title="Rotate 90°">↻</button>
        <button data-act="dup" title="Duplicate page">⧉</button>
        <button data-act="del" title="Delete page">✕</button>
      </span>`;
    t.querySelectorAll('.mini button').forEach((b) => {
      b.onclick = (e) => {
        e.stopPropagation();
        if (b.dataset.act === 'rot') { S.rots[orig] = (deg + 90) % 360; renderThumbs(); }
        else if (b.dataset.act === 'dup') { duplicatePage(orig); }
        else {
          if (S.order.length === 1) { toast('A document needs at least one page', 'err'); return; }
          S.order = S.order.filter((x) => x !== orig);
          if (S.page === orig) S.page = S.order[0];
          renderThumbs(); showPage(S.page, { force: true });
        }
      };
    });
    t.onclick = () => {
      if (S.viewMode === 'continuous') { S.viewMode = 'single'; $('#viewModeBtn').textContent = tr('scroll'); $('#viewModeBtn').classList.remove('on'); }
      if (orig !== S.page || $('#pageWrap').hidden) showPage(orig, { force: true });
    };

    t.ondragstart = (e) => {
      e.dataTransfer.setData('text/plain', String(pos));
      e.dataTransfer.effectAllowed = 'move';
      t.classList.add('dragging');
    };
    t.ondragend = () => { t.classList.remove('dragging'); document.querySelectorAll('.thumb').forEach((x) => x.classList.remove('drop-before', 'drop-after')); };
    t.ondragover = (e) => {
      e.preventDefault();
      const r = t.getBoundingClientRect();
      const before = e.clientY < r.top + r.height / 2;
      t.classList.toggle('drop-before', before);
      t.classList.toggle('drop-after', !before);
    };
    t.ondragleave = () => t.classList.remove('drop-before', 'drop-after');
    t.ondrop = (e) => {
      e.preventDefault();
      const from = +e.dataTransfer.getData('text/plain');
      if (Number.isNaN(from) || from === pos) return;
      const r = t.getBoundingClientRect();
      let insert = e.clientY < r.top + r.height / 2 ? pos : pos + 1;
      const [moved] = S.order.splice(from, 1);
      if (from < insert) insert -= 1;
      S.order.splice(insert, 0, moved);
      renderThumbs();
    };
    box.appendChild(t);
    if (!eager) thumbObserver.observe(t);
  });
}

async function applyPages() {
  if (!S.doc) return;
  const rotations = S.order.map((orig) => ((S.doc.pages[orig].rotation || 0) + (S.rots[orig] || 0)) % 360);
  await mutateJson(`/api/docs/${S.doc.id}/organize`, { order: S.order, rotations }, 'Pages updated');
}

async function addBlankPage() {
  if (!S.doc) return;
  const cur = S.doc.pages[S.page] || { width: 595.28, height: 841.89 };
  await mutateJson(`/api/docs/${S.doc.id}/pages/blank`, { index: S.page + 1, width: cur.width, height: cur.height }, 'Inserted blank page');
}

async function duplicatePage(index) {
  if (!S.doc) return;
  await mutateJson(`/api/docs/${S.doc.id}/pages/duplicate`, { index }, 'Duplicated page');
}

async function loadTranslateConfig() {
  try {
    S.txConfig = await api('/api/translate/config');
    if (S.tool === 'translate') renderPanel();
  } catch {}
}

async function previewTranslateBlock(blk) {
  if (!blk) return;
  const area = $('#txPreviewArea');
  if (area) area.placeholder = S.lang === 'fr' ? 'Traduction en cours…' : 'Translating…';
  try {
    const res = await api('/api/translate/preview', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        text: blk.text,
        source: S.txSource,
        target: S.txTarget,
        engine: S.txEngine,
      }),
    });
    if (S.txBlock?.id === blk.id) {
      S.txPreview = res.translated || '';
      const a = $('#txPreviewArea');
      if (a) a.value = S.txPreview;
    }
  } catch (e) { toast(e.message, 'err'); }
}

async function runPdfTranslate(scope) {
  if (!S.doc) return;
  const fr = S.lang === 'fr';
  busy(true);
  try {
    const body = {
      scope,
      page: S.page,
      source: S.txSource,
      target: S.txTarget,
      engine: S.txEngine,
    };
    if (scope === 'block' && S.txBlock) {
      body.blockRect = S.txBlock.rect;
      body.translatedText = ($('#txPreviewArea')?.value ?? S.txPreview).trim();
    }
    const res = await api(`/api/docs/${S.doc.id}/translate`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
    S.txBlock = null;
    S.txPreview = '';
    adopt(res.info);
    const n = res.result?.translatedBlocks || 0;
    const p = res.result?.pagesProcessed || 0;
    toast(fr ? `${n} bloc(s) traduit(s) sur ${p} page(s)` : `Translated ${n} block(s) across ${p} page(s)`);
    loadPageBlocks(S.page);
  } catch (e) { toast(e.message, 'err'); } finally { busy(false); }
}

(function bindDesktopWindowControls() {
  let bound = false;
  function init() {
    if (bound) return;
    const api = window.pywebview?.api;
    if (!api?.close_window) return;
    bound = true;
    const box = $('#winControls');
    if (box) box.hidden = false;
    $('#winMinBtn')?.addEventListener('click', () => api.minimize_window());
    $('#winMaxBtn')?.addEventListener('click', () => api.toggle_maximize());
    $('#winCloseBtn')?.addEventListener('click', () => api.close_window());
    $('#topBar')?.addEventListener('dblclick', (e) => {
      if (e.target.classList.contains('pywebview-drag-region')) {
        api.toggle_maximize();
      }
    });
  }
  init();
  window.addEventListener('pywebviewready', init);
})();

/* ----------------------------------------------------- OTA updates & notices -- */
let UPD_STATE = null;
let updPollTimer = null;

function renderNoticeBanner(st) {
  const bar = $('#noticeBanner');
  if (!bar) return;
  const n = st?.notice;
  if (!n || !n.message) { bar.hidden = true; return; }
  bar.className = 'notice-banner' + (n.level === 'warn' ? ' warn' : n.level === 'alert' ? ' alert' : '');
  $('#noticeBadge').textContent = n.title || (S.lang === 'fr' ? 'Annonce' : 'Notice');
  $('#noticeText').textContent = n.message;
  const link = $('#noticeLink');
  if (n.linkUrl) {
    link.href = n.linkUrl;
    link.textContent = n.linkLabel || (S.lang === 'fr' ? 'En savoir plus' : 'Learn more');
    link.hidden = false;
  } else {
    link.hidden = true;
  }
  bar.hidden = false;
}

function renderUpdateModal(st) {
  if (!st) return;
  UPD_STATE = st;
  const fr = S.lang === 'fr';
  const dot = $('#updateDot');
  if (dot) dot.hidden = !st.updateAvailable;
  renderNoticeBanner(st);

  if ($('#updTitle')) $('#updTitle').textContent = fr ? 'Mises à jour et nouveautés' : "Updates & What's New";
  if ($('#updCurrentVer')) $('#updCurrentVer').textContent = `PDF Studio v${st.appVersion}`;
  if ($('#updChangelogHead')) $('#updChangelogHead').textContent = fr ? 'Journal des modifications' : 'Changelog';
  if ($('#updCheckBtn')) $('#updCheckBtn').textContent = st.checking ? (fr ? 'Vérification…' : 'Checking…') : (fr ? 'Vérifier' : 'Check now');

  const card = $('#updStatusCard');
  if (card) {
    card.className = 'update-hero' + (st.updateAvailable ? ' available' : '');
    if (st.error) {
      card.innerHTML = `<div><div class="update-hero-title">${esc(fr ? 'Impossible de vérifier les mises à jour' : 'Could not check for updates')}</div><div class="update-hero-sub">${esc(st.error)}</div></div>`;
    } else if (!st.configured) {
      card.innerHTML = `<div><div class="update-hero-title">${esc(fr ? 'Flux OTA prêt à configurer' : 'OTA feed ready to configure')}</div><div class="update-hero-sub">${esc(fr ? 'Définissez l’URL GitHub manifest.json ci-dessous pour activer les mises à jour automatiques.' : 'Set your GitHub manifest.json URL below to enable automatic OTA updates and notices.')}</div></div>`;
    } else if (st.readyToInstall) {
      const badge = st.sha256Verified ? (fr ? ' · SHA-256 vérifié' : ' · SHA-256 verified') : '';
      card.innerHTML = `<div><div class="update-hero-title">${esc(fr ? `Version ${st.latest.version} prête à installer` : `Version ${st.latest.version} ready to install`)}</div><div class="update-hero-sub">${esc((fr ? 'L’application va se mettre à jour et redémarrer' : 'The app will update silently and relaunch') + badge)}</div></div><button class="btn primary sm" id="updInstallNowBtn">${esc(fr ? 'Installer et redémarrer' : 'Install & Restart')}</button>`;
      $('#updInstallNowBtn')?.addEventListener('click', installUpdate);
    } else if (st.updateAvailable && st.latest) {
      card.innerHTML = `<div><div class="update-hero-title">${esc(fr ? `Mise à jour disponible : v${st.latest.version}` : `Update available: v${st.latest.version}`)}</div><div class="update-hero-sub">${esc(st.latest.publishedAt ? `${fr ? 'Publiée le' : 'Published'} ${st.latest.publishedAt}` : '')}</div></div><button class="btn primary sm" id="updDownloadBtn" ${st.downloading ? 'disabled' : ''}>${esc(st.downloading ? (fr ? 'Téléchargement…' : 'Downloading…') : (fr ? 'Télécharger' : 'Download Update'))}</button>`;
      $('#updDownloadBtn')?.addEventListener('click', downloadUpdate);
    } else {
      card.innerHTML = `<div><div class="update-hero-title">${esc(fr ? 'Vous êtes à jour' : "You're up to date")}</div><div class="update-hero-sub">PDF Studio v${esc(st.appVersion)}</div></div>`;
    }
  }

  const pWrap = $('#updProgressWrap');
  if (pWrap) {
    pWrap.hidden = !st.downloading;
    if (st.downloading) {
      $('#updProgressFill').style.width = `${st.downloadProgress || 0}%`;
      const mb = st.downloadedBytes ? ` (${(st.downloadedBytes / 1048576).toFixed(1)} MB)` : '';
      $('#updProgressMeta').textContent = `${fr ? 'Téléchargement de la mise à jour…' : 'Downloading update…'} ${st.downloadProgress || 0}%${mb}`;
    }
  }

  const list = $('#updChangelog');
  if (list) {
    const entries = st.changelog || [];
    list.innerHTML = entries.map((c) => `
      <div class="cl-entry">
        <div class="cl-head">
          <span class="cl-ver">v${esc(c.version || '')}</span>
          <span class="cl-date">${esc(c.date || '')}</span>
        </div>
        <ul class="cl-items">${(c.highlights || []).map((h) => `<li>${esc(h)}</li>`).join('')}</ul>
      </div>
    `).join('');
  }
}

async function fetchUpdateStatus() {
  try {
    const st = await api('/api/updater/status');
    renderUpdateModal(st);
    return st;
  } catch { return null; }
}

async function checkUpdates({ silent = false } = {}) {
  try {
    const st = await api('/api/updater/check', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' });
    renderUpdateModal(st);
    if (!silent) {
      if (st.error) toast(st.error, 'err');
      else if (st.updateAvailable) toast(S.lang === 'fr' ? `Mise à jour v${st.latest.version} disponible` : `Update v${st.latest.version} available`);
      else if (st.configured) toast(S.lang === 'fr' ? 'PDF Studio est à jour' : 'PDF Studio is up to date');
    }
  } catch (e) { if (!silent) toast(e.message, 'err'); }
}

async function downloadUpdate() {
  try {
    const st = await api('/api/updater/download', { method: 'POST' });
    renderUpdateModal(st);
    clearInterval(updPollTimer);
    updPollTimer = setInterval(async () => {
      const cur = await fetchUpdateStatus();
      if (!cur || !cur.downloading) {
        clearInterval(updPollTimer);
        updPollTimer = null;
        if (cur?.readyToInstall) toast(S.lang === 'fr' ? 'Mise à jour téléchargée et vérifiée' : 'Update downloaded & verified');
      }
    }, 450);
  } catch (e) { toast(e.message, 'err'); }
}

async function installUpdate() {
  try {
    toast(S.lang === 'fr' ? 'Lancement de la mise à jour…' : 'Launching updater…');
    await api('/api/updater/install', { method: 'POST' });
  } catch (e) { toast(e.message, 'err'); }
}

async function openUpdateModal() {
  $('#updateModal').hidden = false;
  const st = await fetchUpdateStatus();
  if (st?.configured && !st.lastCheckedAt) checkUpdates({ silent: true });
}

$('#updateBtn')?.addEventListener('click', openUpdateModal);
$('#updCloseBtn')?.addEventListener('click', () => { $('#updateModal').hidden = true; });
$('#updateModal')?.addEventListener('click', (e) => { if (e.target.id === 'updateModal') $('#updateModal').hidden = true; });
$('#updCheckBtn')?.addEventListener('click', () => checkUpdates({ silent: false }));
$('#noticeCloseBtn')?.addEventListener('click', async () => {
  const nid = UPD_STATE?.notice?.id;
  $('#noticeBanner').hidden = true;
  if (nid) {
    await api('/api/updater/dismiss-notice', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ noticeId: nid }),
    }).catch(() => {});
  }
});

// Non-blocking startup status & OTA check
setTimeout(async () => {
  const st = await fetchUpdateStatus();
  if (st?.configured) checkUpdates({ silent: true });
}, 1200);
