<template>
  <section class="editor">
    <h1>Label editor</h1>
    <p>
      This screen edits a template the server stores. It reads the RenderSpec
      document — its page, its stock, its layers and its objects — and changes the
      properties RenderSpec publishes. Open a stored template, start a blank one, or
      create a new one from the document on screen; the layout stays whatever the
      document says.
      Preview renders the document on screen as a render job and shows the page
      beside the form, without storing anything. With Live preview on, the screen
      renders the document again after a change pauses.
    </p>

    <form class="editor__open" @submit.prevent="openTemplate">
      <label class="editor__field">
        Template ID
        <input
          v-model="templateId"
          name="template_id"
          required
          pattern="[a-zA-Z0-9_\-]+"
        />
      </label>
      <button type="submit" :disabled="opening">
        {{ opening ? "Opening…" : "Open" }}
      </button>
    </form>

    <!-- A blank template starts from the document readBlankTemplate() makes: a
         100 × 60 mm page and one empty layer, stored through POST /v1/templates
         (API §8.3), so the screen then edits a stored template as it does any other. -->
    <form class="editor__blank" @submit.prevent="startBlank">
      <p class="editor__blank-title"><strong>Start a blank template</strong></p>
      <p class="editor__blank-hint">
        A blank template is stored with a page of 100 × 60 mm and one empty layer.
        Change the page or add a stock, and add objects, once it opens.
      </p>
      <label class="editor__field">
        New template ID
        <input
          v-model="blankId"
          name="blank_id"
          required
          pattern="[a-zA-Z0-9_\-]+"
        />
      </label>
      <label class="editor__field">
        Name
        <input v-model="blankName" name="blank_name" required />
      </label>
      <button type="submit" :disabled="blanking">
        {{ blanking ? "Starting…" : "Start a blank template" }}
      </button>
      <p v-if="blankNote" class="editor__blank-note" role="alert">{{ blankNote }}</p>
    </form>

    <!-- Opening another template or leaving the screen would discard the edits on
         screen, so the screen asks first. The browser asks in its own way when the
         tab closes or reloads. -->
    <div
      v-if="unsaved"
      class="editor__unsaved"
      role="alertdialog"
      aria-labelledby="editor-unsaved-question"
    >
      <p v-if="unsaved.kind === 'open'" id="editor-unsaved-question">
        Open the template {{ unsaved.id }}? The unsaved changes to the template on
        screen will be lost. There is no undo.
      </p>
      <p v-else-if="unsaved.kind === 'blank'" id="editor-unsaved-question">
        Start a blank template? The unsaved changes to the template on screen will
        be lost. There is no undo.
      </p>
      <p v-else id="editor-unsaved-question">
        Leave this screen? The unsaved changes on screen will be lost. There is no
        undo.
      </p>
      <button type="button" @click="discardChanges">{{ unsavedAction }}</button>
      <button type="button" @click="keepEditing">Keep editing</button>
    </div>

    <p v-if="problem" class="editor__problem" role="alert">
      {{ problem.message }}
      <template v-if="problem.errors?.length">
        <span> The server named these fields:</span>
        <ul>
          <li v-for="entry in problem.errors" :key="`${entry.field} ${entry.message}`">
            <strong>{{ entry.field }}</strong>: {{ entry.message }}
          </li>
        </ul>
      </template>
    </p>
    <!-- A draft this browser stored for the template offers the unsaved edits
         back after a reload, a crash or a closed tab. -->
    <div
      v-if="draftOffer"
      class="editor__draft"
      role="alertdialog"
      aria-labelledby="editor-draft-question"
    >
      <p id="editor-draft-question">
        A draft of the template {{ draftOffer.id }} with unsaved changes is saved
        in this browser{{ draftSavedAt ? ` from ${draftSavedAt}` : "" }}. Restore
        it or discard it.
      </p>
      <button type="button" @click="restoreDraft">Restore the draft</button>
      <button type="button" @click="discardDraft">Discard the draft</button>
    </div>
    <p v-if="draftNote" class="editor__draft-note" role="status">{{ draftNote }}</p>
    <p v-if="draftProblem" class="editor__problem" role="alert">{{ draftProblem }}</p>

    <p v-if="opening">Reading the template…</p>
    <p v-if="pendingStock" class="editor__pending-stock" role="status">
      The stock {{ pendingStock.document?.metadata?.name ?? pendingStock.id }} is chosen.
      Open a template and its grid goes into the document.
    </p>

    <template v-if="edited">
      <h2>{{ edited.name }}</h2>
      <p class="editor__summary">
        {{ edited.id }} — page {{ edited.page?.width }} × {{ edited.page?.height }} mm.
        <template v-if="edited.stock">
          {{ edited.stock.rows }} rows by {{ edited.stock.columns }} columns of
          {{ edited.stock.width }} × {{ edited.stock.height }} mm labels.
        </template>
        <template v-else> Page-absolute: the objects sit on the page itself. </template>
        {{ groups.length }} {{ groups.length === 1 ? "layer" : "layers" }}.
      </p>

      <!-- RenderSpec §4.1 names and describes the document, and §4.2 holds the
           output options the renderer applies to it. The name is a value every
           document must state, so an empty name keeps the stored one. -->
      <form class="editor__document" @submit.prevent>
        <h3>Document and output</h3>
        <p class="editor__document-hint">
          RenderSpec names the document and describes it (§4.1). The output
          options direct how its file is written (§4.2): a format, colour space,
          resolution or PDF version left at Default is absent from the document,
          so the renderer applies the default. Embed fonts and Compress PDF
          streams are on unless unchecked: an unchecked box stores false, and a
          checked box removes the property so the default of true applies. Save
          stores these values with the document.
        </p>
        <label class="editor__field" for="document-name">
          Name (required)
          <input
            id="document-name"
            name="document_name"
            :value="edited.name ?? ''"
            @input="setDocumentName"
          />
        </label>
        <label class="editor__field" for="document-description">
          Description
          <textarea
            id="document-description"
            name="document_description"
            rows="2"
            :value="edited.description ?? ''"
            @input="setDocumentDescription"
          ></textarea>
        </label>
        <label class="editor__field" for="output-format">
          Output format
          <select
            id="output-format"
            name="output_format"
            :value="edited.output?.format ?? ''"
            @change="setOutputChoice('format', $event)"
          >
            <option value="">Default</option>
            <option v-for="option in OUTPUT_FORMATS" :key="option" :value="option">
              {{ option }}
            </option>
          </select>
        </label>
        <label class="editor__field" for="output-color_space">
          Colour space
          <select
            id="output-color_space"
            name="output_color_space"
            :value="edited.output?.color_space ?? ''"
            @change="setOutputChoice('color_space', $event)"
          >
            <option value="">Default (rgb)</option>
            <option
              v-for="option in OUTPUT_COLOR_SPACES"
              :key="option"
              :value="option"
            >
              {{ option }}
            </option>
          </select>
        </label>
        <label class="editor__field" for="output-resolution_dpi">
          Resolution (dpi)
          <input
            id="output-resolution_dpi"
            name="output_resolution_dpi"
            type="number"
            step="1"
            min="72"
            :value="edited.output?.resolution_dpi ?? ''"
            placeholder="Default (300)"
            @input="setOutputDpi"
          />
        </label>
        <label class="editor__field" for="output-pdf_version">
          PDF version
          <select
            id="output-pdf_version"
            name="output_pdf_version"
            :value="edited.output?.pdf_version ?? ''"
            @change="setOutputChoice('pdf_version', $event)"
          >
            <option value="">Default (1.4)</option>
            <option v-for="option in OUTPUT_PDF_VERSIONS" :key="option" :value="option">
              {{ option }}
            </option>
          </select>
        </label>
        <label class="editor__field" for="output-embed_fonts">
          Embed fonts
          <input
            id="output-embed_fonts"
            name="output_embed_fonts"
            type="checkbox"
            :checked="edited.output?.embed_fonts !== false"
            @change="setOutputFlag('embed_fonts', $event)"
          />
        </label>
        <label class="editor__field" for="output-compress">
          Compress PDF streams
          <input
            id="output-compress"
            name="output_compress"
            type="checkbox"
            :checked="edited.output?.compress !== false"
            @change="setOutputFlag('compress', $event)"
          />
        </label>
        <p v-if="documentNote" class="editor__document-note" role="alert">
          {{ documentNote }}
        </p>
      </form>

      <!-- RenderSpec §5.1 holds the page, and §5.2 the stock that turns the page
           into a grid of labels. The canvas beside the outline draws whichever one
           the document states, so a change here is on the page at once. -->
      <form class="editor__sheet" @submit.prevent>
        <h3>Page and stock</h3>
        <p class="editor__sheet-hint">
          RenderSpec sizes the page in millimetres, and the objects of a
          page-absolute document sit on the page itself. A stock sizes one label
          and repeats the layers across a grid of them, so the objects sit on one
          label and the canvas draws that label.
        </p>
        <label
          v-for="field in PAGE_FIELDS"
          :key="field.name"
          class="editor__field"
          :for="`page-${field.name}`"
        >
          {{ field.label }}
          <input
            :id="`page-${field.name}`"
            :name="`page_${field.name}`"
            type="number"
            step="any"
            :value="edited.page?.[field.name] ?? ''"
            @input="setSheetField(edited.page, field, $event)"
          />
        </label>
        <template v-if="edited.stock">
          <label
            v-for="field in STOCK_FIELDS"
            :key="field.name"
            class="editor__field"
            :for="`stock-${field.name}`"
          >
            {{ field.label }}
            <input
              :id="`stock-${field.name}`"
              :name="`stock_${field.name}`"
              type="number"
              step="any"
              :value="edited.stock[field.name] ?? ''"
              @input="setSheetField(edited.stock, field, $event)"
            />
          </label>
          <button type="button" :disabled="busy" @click="dropStock">
            Remove the stock
          </button>
        </template>
        <button v-else type="button" :disabled="busy" @click="makeStock">
          Add a stock of one label per sheet
        </button>
        <!-- API §8.4 lists the stocks the server stores, and §9.2.1 turns one into
             the page and stock a render job would use, so the writer can lay the
             document out on a stock the catalog holds. -->
        <div class="editor__stored-stock">
          <p class="editor__sheet-hint">
            The server stores label stocks (API §8.4). The one you choose replaces
            the page and the stock of this document, through the translation a
            render job applies when it names a stock (§9.2.1).
          </p>
          <button
            type="button"
            :disabled="busy || readingStocks"
            @click="readStocks"
          >
            {{ readingStocks ? "Reading the stored stocks…" : "Read the stored stocks" }}
          </button>
          <label v-if="storedStocks.length" class="editor__field">
            Stored stock
            <select name="stored_stock" :disabled="busy" value="" @change="useStock">
              <option value="">Choose a stored stock</option>
              <option v-for="stock in storedStocks" :key="stock.id" :value="stock.id">
                {{ stock.document?.metadata?.name ?? stock.id }} ({{ stock.id }})
              </option>
            </select>
          </label>
        </div>
        <p v-if="sheetNote" class="editor__sheet-note" role="alert">{{ sheetNote }}</p>
      </form>

      <!-- RenderSpec §7.2 holds the document's `assets` registry, which an `image`
           names by its `asset_id` (§8.2.9, §11 rule 2). An entry is part of the
           document on screen, and an upload stores a file through POST /v1/assets
           (API §8.6) and puts the stored asset's content URL in the registry. -->
      <section class="editor__assets" aria-label="Assets">
        <h3>Assets</h3>
        <p class="editor__assets-hint">
          RenderSpec registers external graphics in the document's assets list
          (§7.2), and an image names one by its id. Add an entry by hand, or
          upload a file to the server and register the asset it stores. Save
          stores the registry with the document.
        </p>
        <ul v-if="assets.length" class="editor__asset-list">
          <li v-for="asset in assets" :key="asset.id" class="editor__asset">
            <strong>{{ asset.id }}</strong>
            <span class="editor__asset-type">{{ asset.type }}</span>
            <span class="editor__asset-source">{{ asset.source }}</span>
            <button type="button" :disabled="busy" @click="dropAsset(asset.id)">
              Remove this asset
            </button>
          </li>
        </ul>
        <p v-else class="editor__assets-hint">
          This document registers no asset, so Add offers no image type.
        </p>
        <form class="editor__asset-add" @submit.prevent="addAssetEntry">
          <label class="editor__field">
            Asset ID
            <input v-model="assetIdDraft" name="asset_registry_id" />
          </label>
          <label class="editor__field">
            Type
            <select v-model="assetTypeDraft" name="asset_registry_type">
              <option v-for="type in ASSET_TYPES" :key="type" :value="type">
                {{ type }}
              </option>
            </select>
          </label>
          <label class="editor__field">
            Source
            <input v-model="assetSourceDraft" name="asset_source" />
          </label>
          <button type="submit" :disabled="busy">Add asset</button>
        </form>
        <form class="editor__asset-upload" @submit.prevent="uploadAsset">
          <label class="editor__field">
            File
            <input
              ref="assetFileInput"
              name="asset_file"
              type="file"
              accept="image/png,image/jpeg,image/svg+xml"
              @change="chooseAssetFile"
            />
          </label>
          <label class="editor__field">
            Asset ID
            <input v-model="uploadId" name="asset_upload_id" />
          </label>
          <button type="submit" :disabled="busy || uploading">
            {{ uploading ? "Uploading…" : "Upload and add" }}
          </button>
        </form>
        <p v-if="assetNote" class="editor__asset-note" role="alert">{{ assetNote }}</p>
      </section>

      <!-- RenderSpec §7.1 holds the document's `fonts` registry, which a `text`
           names through its `font_family` (§8.2.1) and a barcode's caption through
           its `caption_font_family` (§8.2.8). A family holds one or more variants;
           each one names a style, a weight and the source of the font file. -->
      <section class="editor__fonts" aria-label="Fonts">
        <h3>Fonts</h3>
        <p class="editor__fonts-hint">
          RenderSpec registers custom typefaces in the document's fonts list
          (§7.1), and a text names one by its family. A family holds one or more
          variants, each with a style, a weight and a source. Add a variant to a
          family, or start a new family; Save stores the registry with the
          document.
        </p>
        <ul v-if="fonts.length" class="editor__font-list">
          <li v-for="font in fonts" :key="font.family" class="editor__font">
            <strong>{{ font.family }}</strong>
            <ul class="editor__font-variants">
              <li
                v-for="(variant, index) in font.variants ?? []"
                :key="index"
                class="editor__font-variant"
              >
                <span class="editor__font-style">{{ variant.style }}</span>
                <span class="editor__font-weight">{{ variant.weight }}</span>
                <span class="editor__font-source">{{ variant.source }}</span>
                <button
                  type="button"
                  :disabled="busy"
                  @click="dropFontVariant(font.family, index)"
                >
                  Remove this variant
                </button>
              </li>
            </ul>
          </li>
        </ul>
        <p v-else class="editor__fonts-hint">This document registers no font.</p>
        <form class="editor__font-add" @submit.prevent="addFontEntry">
          <label class="editor__field">
            Family
            <input v-model="fontFamilyDraft" name="font_registry_family" />
          </label>
          <label class="editor__field">
            Style
            <select v-model="fontStyleDraft" name="font_registry_style">
              <option v-for="style in FONT_STYLES" :key="style" :value="style">
                {{ style }}
              </option>
            </select>
          </label>
          <label class="editor__field">
            Weight
            <select v-model="fontWeightDraft" name="font_registry_weight">
              <option v-for="weight in FONT_WEIGHTS" :key="weight" :value="weight">
                {{ weight }}
              </option>
            </select>
          </label>
          <label class="editor__field">
            Source
            <input v-model="fontSourceDraft" name="font_registry_source" />
          </label>
          <button type="submit" :disabled="busy">Add font variant</button>
        </form>
        <p v-if="fontNote" class="editor__font-note" role="alert">{{ fontNote }}</p>
      </section>

      <!-- RenderSpec §4 and §10 hold the document's `data` rows; a text, barcode
           or qrcode content names a value as {{name}} (§10.1), and in stock-grid
           mode record i fills label i (§10.2). The Preview row choice sends that
           row as the render job's `data`, which API §9.2.2 rule 3 applies in
           place of the document's rows. -->
      <section class="editor__data" aria-label="Data rows">
        <h3>Data rows</h3>
        <p class="editor__data-hint">
          RenderSpec holds variable data in the document's data list (§4, §10):
          each row is a record of values, and a text, barcode or qrcode content
          names one as <code v-pre>{{name}}</code>. In stock-grid mode record i
          fills label i (§10.2); a page-absolute document resolves these names to
          empty text. A row added, removed or imported joins the unsaved document,
          and Save stores it with the document.
        </p>
        <ul v-if="dataRows.length" class="editor__data-rows">
          <li v-for="(row, at) in dataRows" :key="at" class="editor__data-row">
            <strong>Row {{ at + 1 }}</strong>
            <span class="editor__data-values">{{ describeDataRow(row) }}</span>
            <button type="button" :disabled="busy" @click="dropDataRow(at)">
              Remove this row
            </button>
          </li>
        </ul>
        <p v-else class="editor__data-hint">This document holds no data row.</p>
        <label v-if="dataRows.length" class="editor__field">
          Preview row
          <select
            name="preview_row"
            :value="previewRow"
            :disabled="busy"
            @change="choosePreviewRow"
          >
            <option value="">All rows, as the document stands</option>
            <option v-for="(row, at) in dataRows" :key="at" :value="String(at)">
              Row {{ at + 1 }}: {{ describeDataRow(row) }}
            </option>
          </select>
        </label>
        <p v-if="dataRows.length" class="editor__data-hint">
          Preview with a row chosen sends that row as the render job's data, in
          place of the document's rows (API §9.2.2 rule 3). In stock-grid mode the
          first label shows the row and the other labels stay empty; a
          page-absolute document resolves placeholders to empty text (§10.2).
        </p>
        <form class="editor__data-add" @submit.prevent="addDataRowEntry">
          <template v-if="dataColumns.length">
            <label
              v-for="column in dataColumns"
              :key="column"
              class="editor__field"
              :for="`data-${column}`"
            >
              {{ column }}
              <input
                :id="`data-${column}`"
                v-model="dataValues[column]"
                :name="`data_${column}`"
              />
            </label>
          </template>
          <template v-else>
            <label class="editor__field">
              Variable name
              <input v-model="dataNewName" name="data_variable" />
            </label>
            <label class="editor__field">
              Value
              <input v-model="dataNewValue" name="data_value" />
            </label>
          </template>
          <button type="submit" :disabled="busy">Add a row</button>
          <p class="editor__data-hint">
            Add asks for the variables the document's content names as
            <code v-pre>{{name}}</code> and the keys its rows already hold.
          </p>
        </form>
        <form class="editor__data-csv" @submit.prevent="importDataCsv">
          <label class="editor__field">
            CSV
            <textarea v-model="dataCsv" name="data_csv" rows="3"></textarea>
          </label>
          <button type="submit" :disabled="busy">Import CSV</button>
          <p class="editor__data-hint">
            The first line names the columns and each later line is one row. A
            value with commas or line breaks goes in double quotes. Import
            replaces the rows on screen; Undo puts the old rows back.
          </p>
        </form>
        <p v-if="dataNote" class="editor__data-note" role="alert">{{ dataNote }}</p>
      </section>

      <div class="editor__body">
        <div class="editor__outline">
          <h3>Layers and objects</h3>
          <ul class="editor__layers">
            <li v-for="group in groups" :key="group.key">
              <p
                class="editor__layer"
                :class="{ 'editor__layer--selected': selectedLayer === group.index }"
              >
                <button
                  type="button"
                  class="editor__layer-name"
                  @click="selectLayer(group.index)"
                >
                  <strong>{{ group.layer.name }}</strong>
                  <span class="editor__layer-id">{{ group.layer.id }}</span>
                </button>
                <span class="editor__count">
                  {{ group.entries.length }}
                  {{ group.entries.length === 1 ? "object" : "objects" }}
                </span>
                <span v-if="group.layer.visible === false" class="editor__layer-state">
                  Hidden
                </span>
                <span
                  v-else-if="typeof group.layer.opacity === 'number'"
                  class="editor__layer-state"
                >
                  Opacity {{ group.layer.opacity }}
                </span>
              </p>
              <ul class="editor__objects">
                <li
                  v-for="entry in group.entries"
                  :key="entry.path"
                  :style="{ paddingLeft: `${(entry.path.split('.objects').length - 1) * 1}rem` }"
                >
                  <button
                    type="button"
                    class="editor__object"
                    :class="{ 'editor__object--selected': selected?.path === entry.path }"
                    @click="select(entry)"
                  >
                    <strong>{{ entry.object.id }}</strong>
                    <span class="editor__type">{{ entry.object.type }}</span>
                    <span class="editor__value">{{ describe(entry.object) }}</span>
                  </button>
                </li>
              </ul>
            </li>
          </ul>
          <p class="editor__add-layer">
            <button type="button" :disabled="busy" @click="appendLayer">
              Add a layer
            </button>
            The new layer joins the top of the drawing order, so the renderer draws
            it after every other layer, over the whole page (§6 rule 2).
          </p>
          <form v-if="groups.length" class="editor__add" @submit.prevent="addObject">
            <h3>Add an object</h3>
            <p class="editor__add-hint">
              The object joins the layer or group you name with the properties
              RenderSpec requires of its type. Its id must be one that layer does
              not hold, a group's children included. A <code>group</code> starts
              with no child: add one by naming the group here. A
              <code>points</code> list is written as <code>x,y</code> pairs
              separated by spaces, such as <code>0,0 10,0 10,5</code>.
            </p>
            <label class="editor__field">
              Layer or group
              <select v-model="addTarget" name="add_parent">
                <option v-for="target in addTargets" :key="target.path" :value="target.path">
                  {{ target.name }}
                </option>
              </select>
            </label>
            <label class="editor__field">
              Type
              <select v-model="addType" name="add_type">
                <option v-for="type in addTypes" :key="type" :value="type">
                  {{ type }}
                </option>
              </select>
            </label>
            <label class="editor__field">
              ID
              <input v-model="addId" name="add_object_id" pattern="[a-zA-Z0-9_\-]+" />
            </label>
            <label class="editor__field">
              X (mm)
              <input v-model="addX" name="add_x" type="number" step="any" />
            </label>
            <label class="editor__field">
              Y (mm)
              <input v-model="addY" name="add_y" type="number" step="any" />
            </label>
            <label
              v-for="field in addFields"
              :key="field.name"
              class="editor__field"
              :for="`add-${field.name}`"
            >
              <span>{{ field.label }} (required)</span>
              <select
                v-if="field.kind === 'select'"
                :id="`add-${field.name}`"
                :name="`add_${field.name}`"
                v-model="addValues[field.name]"
              >
                <option v-for="option in field.options" :key="option" :value="option">
                  {{ option }}
                </option>
              </select>
              <!-- An asset field names the ids the document's registry holds, so the
                   image Add makes names an asset the document carries (§8.3). -->
              <select
                v-else-if="field.kind === 'asset'"
                :id="`add-${field.name}`"
                :name="`add_${field.name}`"
                v-model="addValues[field.name]"
              >
                <option v-for="id in assetIds" :key="id" :value="id">{{ id }}</option>
              </select>
              <input
                v-else
                :id="`add-${field.name}`"
                :name="`add_${field.name}`"
                :type="field.kind === 'number' ? 'number' : 'text'"
                :step="field.kind === 'number' ? 'any' : undefined"
                v-model="addValues[field.name]"
              />
            </label>
            <button type="submit">Add</button>
            <p v-if="addNote" class="editor__add-note" role="alert">{{ addNote }}</p>
          </form>
          <p v-if="groups.length === 0">This document holds no layers.</p>
        </div>

        <div class="editor__canvas">
          <h3>Canvas</h3>
          <label v-if="sheetFrames.length" class="editor__sheet-view-toggle">
            <input v-model="sheetView" name="sheet_view" type="checkbox" />
            Show the whole sheet ({{ sheetFrames.length }}
            {{ sheetFrames.length === 1 ? "label" : "labels" }})
          </label>
          <p class="editor__canvas-hint">
            The shapes the document draws, in drawing order: a later object covers
            an earlier one. Click a shape to select its object, and drag it to move
            it. A selected object with a size draws its box and three handles: the
            square at the corner changes its size, the square set back from that
            corner scales the object, and the round handle just inside the top edge
            turns it.
            The canvas is a guide, with no fonts, no
            barcode bars and no asset pixels; Preview shows the page the renderer
            makes.
          </p>
          <svg
            v-if="!showSheet"
            class="editor__page"
            :viewBox="`0 0 ${canvasPage.width} ${canvasPage.height}`"
            role="img"
            :aria-label="`The objects of ${edited.name} on its ${canvasPage.stock ? 'label' : 'page'}`"
          >
            <rect
              class="editor__sheet"
              x="0"
              y="0"
              :width="canvasPage.width"
              :height="canvasPage.height"
            />
            <g
              v-for="shape in canvasShapes"
              :key="shape.path"
              class="editor__figure"
              :class="{
                'editor__figure--selected': shape.path === selected?.path,
                'editor__figure--empty': shape.empty,
                'editor__figure--dragging': shape.path === drag?.path,
              }"
              :data-path="shape.path"
              :transform="shape.transform || undefined"
              :opacity="shape.opacity === 1 ? undefined : shape.opacity"
              @pointerdown="startDrag(shape, $event)"
              @pointermove="onDrag"
              @pointerup="endDrag"
              @pointercancel="endDrag"
              @click="onFigureClick(shape)"
            >
              <title>{{ shape.title }}</title>
              <text v-if="shape.element === 'text'" v-bind="shape.attrs">
                {{ shape.text }}
              </text>
              <circle v-else-if="shape.element === 'circle'" v-bind="shape.attrs" />
              <ellipse v-else-if="shape.element === 'ellipse'" v-bind="shape.attrs" />
              <line v-else-if="shape.element === 'line'" v-bind="shape.attrs" />
              <polyline v-else-if="shape.element === 'polyline'" v-bind="shape.attrs" />
              <polygon v-else-if="shape.element === 'polygon'" v-bind="shape.attrs" />
              <path v-else-if="shape.element === 'path'" v-bind="shape.attrs" />
              <rect v-else v-bind="shape.attrs" />
              <!-- The handles sit on the object's own box, so they are drawn only
                   for an object whose document states a size. -->
              <template v-if="shape.path === selected?.path && shape.box">
                <rect
                  class="editor__selection"
                  :x="shape.box.x"
                  :y="shape.box.y"
                  :width="shape.box.width"
                  :height="shape.box.height"
                  vector-effect="non-scaling-stroke"
                />
                <rect
                  v-if="resizeFieldsOf(shape.type)"
                  class="editor__resize"
                  v-bind="handleOf(shape)"
                  vector-effect="non-scaling-stroke"
                  @pointerdown="startResize(shape, $event)"
                  @pointermove="onResize"
                  @pointerup="endResize"
                  @pointercancel="endResize"
                />
                <rect
                  class="editor__scale"
                  v-bind="scaleHandleOf(shape)"
                  vector-effect="non-scaling-stroke"
                  @pointerdown="startScale(shape, $event)"
                  @pointermove="onScale"
                  @pointerup="endScale"
                  @pointercancel="endScale"
                />
                <circle
                  class="editor__turn"
                  v-bind="turnHandleOf(shape)"
                  vector-effect="non-scaling-stroke"
                  @pointerdown="startTurn(shape, $event)"
                  @pointermove="onTurn"
                  @pointerup="endTurn"
                  @pointercancel="endTurn"
                />
              </template>
            </g>
          </svg>
          <!-- RenderSpec §5.2: with a stock the origin is one label, and the
               renderer repeats the layers across the rows and columns of the
               grid. The sheet view draws that grid on the page so the writer
               can check placement, count and overflow before printing. -->
          <svg
            v-else
            class="editor__sheet-view"
            :viewBox="`0 0 ${sheetPage.width} ${sheetPage.height}`"
            role="img"
            :aria-label="`The ${sheetFrames.length} labels of ${edited.name} on its ${sheetPage.width} by ${sheetPage.height} mm page`"
          >
            <defs>
              <clipPath id="editor-label-clip">
                <rect
                  x="0"
                  y="0"
                  :width="canvasPage.width"
                  :height="canvasPage.height"
                />
              </clipPath>
            </defs>
            <rect
              class="editor__sheet"
              x="0"
              y="0"
              :width="sheetPage.width"
              :height="sheetPage.height"
            />
            <g
              v-for="frame in sheetFrames"
              :key="`${frame.row}-${frame.column}`"
              class="editor__label-frame"
              :class="{ 'editor__label-frame--outside': frame.outside }"
              :data-row="frame.row"
              :data-column="frame.column"
            >
              <title>
                Label {{ frame.index }}: row {{ frame.row + 1 }}, column
                {{ frame.column + 1 }}, at {{ frame.at }}
              </title>
              <rect
                class="editor__label-box"
                :x="frame.x"
                :y="frame.y"
                :width="frame.width"
                :height="frame.height"
                vector-effect="non-scaling-stroke"
              />
              <g :transform="`translate(${frame.x} ${frame.y})`">
                <g clip-path="url(#editor-label-clip)">
                  <g
                    v-for="shape in canvasShapes"
                    :key="shape.path"
                    class="editor__figure editor__figure--readonly"
                    :class="{ 'editor__figure--empty': shape.empty }"
                    :transform="shape.transform || undefined"
                    :opacity="shape.opacity === 1 ? undefined : shape.opacity"
                  >
                    <text v-if="shape.element === 'text'" v-bind="shape.attrs">
                      {{ shape.text }}
                    </text>
                    <circle
                      v-else-if="shape.element === 'circle'"
                      v-bind="shape.attrs"
                    />
                    <ellipse
                      v-else-if="shape.element === 'ellipse'"
                      v-bind="shape.attrs"
                    />
                    <line v-else-if="shape.element === 'line'" v-bind="shape.attrs" />
                    <polyline
                      v-else-if="shape.element === 'polyline'"
                      v-bind="shape.attrs"
                    />
                    <polygon
                      v-else-if="shape.element === 'polygon'"
                      v-bind="shape.attrs"
                    />
                    <path v-else-if="shape.element === 'path'" v-bind="shape.attrs" />
                    <rect v-else v-bind="shape.attrs" />
                  </g>
                </g>
              </g>
            </g>
          </svg>
          <p v-if="showSheet && canvasShapes.length === 0" class="editor__canvas-note">
            This sheet holds no visible object.
          </p>
          <p v-if="showSheet && sheetFrames.length" class="editor__canvas-note">
            The sheet view draws all {{ sheetFrames.length }}
            {{ sheetFrames.length === 1 ? "label" : "labels" }} on the
            {{ sheetPage.width }} × {{ sheetPage.height }} mm page: {{ sheetRows }}
            {{ sheetRows === 1 ? "row" : "rows" }} by {{ sheetColumns }}
            {{ sheetColumns === 1 ? "column" : "columns" }}, placed from the left
            and top margins at the label pitch (§5.2). Each label draws the same
            objects, clipped to the label frame as the renderer clips them. Turn
            this off to drag, resize or turn an object on one label.
          </p>
          <p
            v-if="showSheet && sheetOutside"
            class="editor__canvas-note editor__canvas-note--outside"
            role="status"
          >
            {{ sheetOutside }}
            {{ sheetOutside === 1 ? "label extends" : "labels extend" }} past the
            right or bottom edge of the page. Check the rows, columns, pitches and
            margins in the page and stock form.
          </p>
          <p v-if="!showSheet && canvasPage.stock" class="editor__canvas-note">
            The canvas shows one label of the stock. The renderer repeats it
            across the sheet; turn on Show the whole sheet to see all
            {{ sheetFrames.length }} labels on the page.
          </p>
          <p
            v-if="!showSheet && !canvasPage.stock && canvasShapes.length === 0"
            class="editor__canvas-note"
          >
            This document holds no visible object.
          </p>
        </div>

        <div class="editor__panel">
          <h3>Properties</h3>
          <!-- RenderSpec draws a layer as a whole, over the page (§6), so the panel
               edits the layer the outline selects beside the objects it holds. -->
          <template v-if="layer">
            <p class="editor__subject">
              <strong>{{ layer.name }}</strong> (layer) at
              <code>layers[{{ selectedLayer }}]</code>
            </p>
            <div class="editor__order">
              <button
                type="button"
                :disabled="busy || selectedLayer === 0"
                @click="moveLayerBy(-1)"
              >
                Send this layer back one place
              </button>
              <button
                type="button"
                :disabled="busy || selectedLayer >= layers.length - 1"
                @click="moveLayerBy(1)"
              >
                Bring this layer forward one place
              </button>
              <button
                type="button"
                class="editor__delete"
                :disabled="busy"
                @click="deleteLayer"
              >
                Delete this layer
              </button>
            </div>
            <label class="editor__field" for="layer-name">
              Name
              <input
                id="layer-name"
                name="layer_name"
                :value="layer.name ?? ''"
                @input="renameLayerName"
              />
            </label>
            <label class="editor__field" for="layer-id">
              ID
              <input
                id="layer-id"
                name="layer_id"
                :value="layer.id ?? ''"
                @input="renameLayerId"
              />
            </label>
            <label class="editor__field" for="layer-visible">
              Visible
              <input
                id="layer-visible"
                name="layer_visible"
                type="checkbox"
                :checked="layer.visible !== false"
                @change="setLayerVisible"
              />
            </label>
            <label class="editor__field" for="layer-opacity">
              Opacity (0 to 1)
              <input
                id="layer-opacity"
                name="layer_opacity"
                type="number"
                step="any"
                min="0"
                max="1"
                :value="layer.opacity ?? 1"
                @input="setLayerOpacity"
              />
            </label>
            <p class="editor__layer-hint">
              RenderSpec draws the layers in the order the array holds them, the
              first as the background and the last over it (§6 rule 2). A hidden
              layer draws none of its objects, and its opacity multiplies down to
              every object in it (§6 rule 3).
            </p>
          </template>
          <template v-else-if="selected">
            <p class="editor__subject">
              <strong>{{ selected.object.id }}</strong> ({{ selected.object.type }}) at
              <code>{{ selected.path }}</code>
            </p>
            <div class="editor__order">
              <button
                type="button"
                class="editor__duplicate"
                :disabled="busy"
                @click="duplicateSelected"
              >
                Duplicate this object
              </button>
              <button
                type="button"
                class="editor__delete"
                :disabled="busy"
                @click="deleteObject"
              >
                Delete this object
              </button>
              <button type="button" :disabled="busy || !canMoveBack" @click="move(-1)">
                Send back one place
              </button>
              <button type="button" :disabled="busy || !canMoveForward" @click="move(1)">
                Bring forward one place
              </button>
            </div>
            <!-- RenderSpec holds an object in one layer or in one group of a layer
                 (§8.2.12), so Move to offers every layer and group of the document,
                 apart from the place that holds the object now. -->
            <label v-if="moveTargets.length" class="editor__field">
              Move to
              <select name="move_parent" :disabled="busy" @change="moveInto">
                <option value="">Choose a layer or group</option>
                <option v-for="target in moveTargets" :key="target.path" :value="target.path">
                  {{ target.name }}
                </option>
              </select>
            </label>
            <p v-if="moveTargets.length" class="editor__move-hint">
              A layer or group that already holds an object with this id is not
              offered, because RenderSpec keeps an id unique in its layer, a group's
              children counted (§11 rule 6).
            </p>
            <p v-if="fields.length === 0">This object type publishes no editable property.</p>
            <form class="editor__properties">
              <label
                v-for="field in fields"
                :key="field.name"
                class="editor__field"
                :for="fieldId(field)"
              >
                <span>
                  {{ field.label }}
                  <template v-if="field.required">(required)</template>
                </span>
                <input
                  v-if="field.kind === 'number'"
                  :id="fieldId(field)"
                  :name="field.name"
                  type="number"
                  step="any"
                  :value="selected.object[field.name] ?? ''"
                  @input="change(field, $event)"
                />
                <input
                  v-else-if="field.kind === 'boolean'"
                  :id="fieldId(field)"
                  :name="field.name"
                  type="checkbox"
                  :checked="selected.object[field.name] === true"
                  @change="change(field, $event)"
                />
                <select
                  v-else-if="field.kind === 'select'"
                  :id="fieldId(field)"
                  :name="field.name"
                  :value="selected.object[field.name] ?? ''"
                  @change="change(field, $event)"
                >
                  <option v-if="!field.required" value="">Default</option>
                  <option v-for="option in field.options" :key="option" :value="option">
                    {{ option }}
                  </option>
                </select>
                <input
                  v-else
                  :id="fieldId(field)"
                  :name="field.name"
                  type="text"
                  :value="field.kind === 'points' ? pointsDraft : selected.object[field.name] ?? ''"
                  @input="change(field, $event)"
                />
              </label>
            </form>
            <!-- RenderSpec §9.1 holds the object's `transforms` as an array of
                 operations, so the panel lists them here and adds one at a time. -->
            <div class="editor__transforms">
              <h4>Transforms</h4>
              <p class="editor__transform-hint">
                RenderSpec applies each entry after the object's own rotation and
                scale, in the order the list gives it (§9.1), and the canvas draws
                the list as it stands.
              </p>
              <ol v-if="transforms.length" class="editor__transform-list">
                <li v-for="(operation, at) in transforms" :key="at">
                  <span class="editor__transform">{{ describeTransform(operation) }}</span>
                  <button type="button" :disabled="busy" @click="removeTransform(at)">
                    Remove this transform
                  </button>
                </li>
              </ol>
              <p v-else class="editor__transform-hint">This object states no transform.</p>
              <form class="editor__transform-add" @submit.prevent="addTransform">
                <label class="editor__field">
                  Operation
                  <select v-model="transformType" name="transform_type">
                    <option v-for="type in transformTypes" :key="type" :value="type">
                      {{ type }}
                    </option>
                  </select>
                </label>
                <label
                  v-for="field in transformFields"
                  :key="field.name"
                  class="editor__field"
                  :for="`transform-${field.name}`"
                >
                  <span>
                    {{ field.label }}
                    <template v-if="field.required">(required)</template>
                  </span>
                  <input
                    :id="`transform-${field.name}`"
                    :name="`transform_${field.name}`"
                    type="number"
                    step="any"
                    v-model="transformValues[field.name]"
                  />
                </label>
                <button type="submit" :disabled="busy">Add transform</button>
                <p v-if="transformNote" class="editor__transform-note" role="alert">
                  {{ transformNote }}
                </p>
              </form>
            </div>
          </template>
          <p v-else>Select an object or a layer to change its properties.</p>
          <p v-if="editNote" class="editor__edit-note" role="status">
            {{ editNote }}
          </p>
          <p v-if="layerNote" class="editor__layer-note" role="alert">
            {{ layerNote }}
          </p>
        </div>

        <div class="editor__preview">
          <h3>Preview</h3>
          <p v-if="previewing" class="editor__preview-status">
            <template v-if="previewJob">
              Job {{ previewJob.id }} is {{ previewJob.status }}.
            </template>
            <template v-else>Submitting the document on screen…</template>
          </p>
          <p v-if="previewProblem" class="editor__problem" role="alert">
            {{ previewProblem.message }}
            <template v-if="previewProblem.errors?.length">
              <span> The server named these fields:</span>
              <ul>
                <li
                  v-for="entry in previewProblem.errors"
                  :key="`${entry.field} ${entry.message}`"
                >
                  <strong>{{ entry.field }}</strong>: {{ entry.message }}
                </li>
              </ul>
            </template>
          </p>
          <template v-if="previewUrl">
            <iframe
              class="editor__frame"
              :src="previewUrl"
              :title="`Rendered ${previewName}`"
            ></iframe>
            <p><a :href="previewUrl" :download="previewName">{{ previewName }}</a></p>
          </template>
          <p v-else-if="live" class="editor__preview-hint">
            Live preview renders the document after the change pauses. Nothing is
            stored.
          </p>
          <p v-else-if="!previewing && !previewProblem" class="editor__preview-hint">
            Press Preview to render the document on screen. Nothing is stored.
          </p>
        </div>
      </div>

      <div class="editor__actions">
        <button type="button" :disabled="busy" @click="preview">Preview</button>
        <label class="editor__live">
          <input v-model="live" name="live_preview" type="checkbox" />
          Live preview
        </label>
        <button type="button" :disabled="busy" @click="validate">Validate</button>
        <button type="button" :disabled="busy" @click="save">Save</button>
        <button type="button" :disabled="busy || !canUndo" @click="undo">Undo</button>
        <button type="button" :disabled="busy || !canRedo" @click="redo">Redo</button>
        <span v-if="dirty" class="editor__dirty">Unsaved changes.</span>
      </div>

      <p v-if="historyNote" class="editor__history" role="status">{{ historyNote }}</p>

      <p v-if="requiredNote" class="editor__required" role="status">{{ requiredNote }}</p>
      <p v-if="checked" class="editor__checked" role="status">
        The server accepts this document.
        <template v-if="checked.warnings?.length">
          <span> It reports these warnings:</span>
          <ul>
            <li v-for="entry in checked.warnings" :key="`${entry.field} ${entry.message}`">
              <strong>{{ entry.field }}</strong>: {{ entry.message }}
            </li>
          </ul>
        </template>
      </p>
      <p v-if="saved" class="editor__saved" role="status">
        Saved. The server holds this document with the id {{ saved.id }}{{ saved.updated_at ? `, updated ${saved.updated_at}` : "" }}.
      </p>
      <p v-if="created" class="editor__saved" role="status">
        Created. The server holds a new template with the id {{ created.id }}.
        This screen now edits it.
      </p>

      <form class="editor__create" @submit.prevent="create">
        <h3>New template from this document</h3>
        <p class="editor__create-hint">
          The server stores a copy of this document under the id and name you give,
          through the create operation API §8.3 publishes. The stored template this
          screen opened is left as it is.
        </p>
        <label class="editor__field">
          New template ID
          <input
            v-model="newId"
            name="new_id"
            required
            pattern="[a-zA-Z0-9_\-]+"
          />
        </label>
        <label class="editor__field">
          New name
          <input v-model="newName" name="new_name" required />
        </label>
        <button type="submit" :disabled="creating">
          {{ creating ? "Creating…" : "Create" }}
        </button>
      </form>

      <p class="editor__note">
        Preview renders the document as it stands and stores nothing, so an edit that
        is not saved is still the page beside the form. Save keeps the document the
        server holds, and Create stores it as a new template. Undo and Redo step
        through the local history of the open document; opening a template or saving
        clears that history.
      </p>
    </template>
  </section>
</template>

<script setup>
import { computed, onBeforeUnmount, ref, shallowRef, watch } from "vue";
import { onBeforeRouteLeave, useRoute, useRouter } from "vue-router";

import { request, requestFile } from "../api/client.js";
import { readDraft, removeDraft, writeDraft } from "../editor/draft.js";
import {
  canvasPageOf,
  canvasShapesOf,
  resizeFieldsOf,
  sheetFramesOf,
} from "../editor/canvas.js";
import {
  ADD_TYPES,
  ASSET_TYPES,
  FONT_STYLES,
  FONT_WEIGHTS,
  OUTPUT_COLOR_SPACES,
  OUTPUT_FORMATS,
  OUTPUT_PDF_VERSIONS,
  PAGE_FIELDS,
  STOCK_FIELDS,
  TRANSFORM_TYPES,
  addAsset,
  addFont,
  addLayer,
  addStock,
  addTargetsOf,
  applyStock,
  addTypesFor,
  addDataRow,
  assetTypeOf,
  assetsOf,
  dataColumnsOf,
  dataRowsOf,
  describe,
  describeDataRow,
  describeTransform,
  duplicateObject,
  fieldsFor,
  fontsOf,
  layerIdsOf,
  moveLayer,
  moveObject,
  moveObjectTo,
  moveTargetsOf,
  objectsOf,
  ownerOf,
  pointsText,
  readAsset,
  readBlankTemplate,
  readDataCsv,
  readDocumentName,
  readFieldNumber,
  readFontVariant,
  readOutputChoice,
  readOutputDpi,
  readPoints,
  readSheetField,
  readTransform,
  removeAsset,
  removeDataRow,
  removeFontVariant,
  removeLayer,
  removeObject,
  requiredFieldsFor,
  setDataRows,
  setOutputValue,
  transformFieldsFor,
} from "../editor/document.js";

// A job the server runs finishes long before this; the screen stops following it
// so a job it cannot observe leaves a reason on screen instead of spinning.
const POLL_MS = 500;
const POLL_LIMIT = 120;

// Live preview waits this long after the last change before it submits a render
// job, so a run of keystrokes makes one job. A change or a newer render makes an
// older job's answer stale.
const LIVE_DELAY_MS = 600;

// Undo and redo keep at most this many steps of the open document, so a long
// session with many changes stays bounded.
const HISTORY_LIMIT = 50;

// The smallest size a resize leaves on an object, in millimetres. RenderSpec
// requires a positive `width`, `height`, `r`, `rx`, `ry` and `size` for the types
// the canvas resizes, so a resize stops here rather than at zero.
const MIN_SIZE = 0.1;

// RenderSpec publishes no bound on `scale_x` and `scale_y`, but a scale of zero
// collapses an object to nothing, so a scale on the canvas stops here.
const MIN_SCALE = 0.01;

const route = useRoute();
const router = useRouter();
const templateId = ref("");
const edited = ref(null);
const selected = ref(null);
// The layer the outline selected, by its place in the document's `layers`, or null
// when the panel shows an object. RenderSpec draws a layer as a whole (§6).
const selectedLayer = ref(null);
const problem = ref(null);
const opening = ref(false);
const busy = ref(false);
const dirty = ref(false);
const checked = ref(null);
const saved = ref(null);
const requiredNote = ref(null);
const created = ref(null);
const creating = ref(false);
const newId = ref("");
const newName = ref("");
const previewing = ref(false);
const previewProblem = ref(null);
const previewJob = ref(null);
const previewUrl = ref(null);
const previewName = ref(null);
// Live preview: when this is on, a change to the document renders again after the
// typing pauses. The manual Preview button stays.
const live = ref(false);
// Undo and redo: the local history of the open document. Each entry is a JSON
// snapshot of the document on screen; `historyDoc` is the snapshot the document
// matches and `savedDoc` the one the server holds, so an undo back to the saved
// document is not dirty.
const undoStack = shallowRef([]);
const redoStack = shallowRef([]);
const historyNote = ref(null);
let historyDoc = null;
let savedDoc = null;
let gestureBase = null;
const addTarget = ref("");
const addType = ref(ADD_TYPES[0]);
const addId = ref("");
const addX = ref("0");
const addY = ref("0");
const addValues = ref({});
const addNote = ref(null);
const editNote = ref(null);
// The blank template form: the id and name the writer typed, the note a refused
// value gets, and whether the store is on its way.
const blankId = ref("");
const blankName = ref("");
const blankNote = ref(null);
const blanking = ref(false);
// The question the screen asks before unsaved changes are lost: opening another
// template, starting a blank one or leaving the screen. Its value names what the
// answer will do: open the template `id`, start the blank `document`, or leave for
// the place `to`.
const unsaved = ref(null);
// The browser-stored draft offered back when a template opens, the note the last
// draft action left, and the reason a draft could not be stored.
const draftOffer = ref(null);
const draftNote = ref(null);
const draftProblem = ref(null);
// Set while the answer to the leave question is on its way, so the route guard
// lets that one navigation pass.
let leaveAllowed = false;
// The text the panel's `points` field shows. It follows the selected object and
// holds what the writer types until the text is a valid list, so a refused text
// stays in the field instead of snapping back to the stored list.
const pointsDraft = ref("");
const layerNote = ref(null);
// The answer the page and stock form leaves after an edit, or the rule a value
// broke, so a refused size says why the form kept the stored one.
const sheetNote = ref(null);
// Whether the canvas draws the whole sheet of a stock, or one label of it.
const sheetView = ref(false);
// The stocks the server stores (API §8.4), read when the writer asks for them, and
// the read in progress, so the button says what it is doing.
const storedStocks = ref([]);
const readingStocks = ref(false);
// The stock a link named, which waits here until a document is open to put its grid
// in.
const pendingStock = ref(null);
// The answer the document and output form leaves after an edit, or the rule a value
// broke, so a refused value says why the form kept the stored one.
const documentNote = ref(null);
// The Assets section (§7.2): the id, type and source the add form holds, the file
// and registry id the upload form holds, whether an upload is on its way, and the
// note the last asset change left on screen.
const assetIdDraft = ref("");
const assetTypeDraft = ref(ASSET_TYPES[0]);
const assetSourceDraft = ref("");
const uploadFile = ref(null);
const uploadId = ref("");
const uploading = ref(false);
const assetNote = ref(null);
const assetFileInput = ref(null);
// The Fonts section (§7.1): the family, style, weight and source the add form
// holds, and the note the last font change left on screen.
const fontFamilyDraft = ref("");
const fontStyleDraft = ref(FONT_STYLES[0]);
const fontWeightDraft = ref(FONT_WEIGHTS[0]);
const fontSourceDraft = ref("");
const fontNote = ref(null);
// The Data section (§4, §10): the row values the add form holds, the variable and
// value of a first row when the document names no variable yet, the CSV text, the
// row the preview renders, and the note the last data change left on screen.
const dataValues = ref({});
const dataNewName = ref("");
const dataNewValue = ref("");
const dataCsv = ref("");
const dataNote = ref(null);
// The chosen row of the preview, as the string index the field holds, or "" for
// all rows: the document's own `data`, as the job renders it.
const previewRow = ref("");
const transformType = ref(TRANSFORM_TYPES[0]);
const transformValues = ref({});
const transformNote = ref(null);
// The drag in progress: the object it moves, where the pointer started, the x and
// y it started from and the matrix of the layer or group that holds the object.
const drag = ref(null);
const resize = ref(null);
// The turn and the scale in progress: the object they change, the pointer that
// started it and the angle or scales it started from.
const turn = ref(null);
const scaling = ref(null);
// A browser sends a click after a drag ends. That click selects the object again
// and would wipe the note that says where the drag put it, so it is swallowed.
let swallowClick = false;
let timer = null;
let wake = null;
let run = 0;
let liveTimer = null;

const entries = computed(() => objectsOf(edited.value));

/** The plane the canvas draws, and each object's shape on it, in drawing order. */
const canvasPage = computed(() => canvasPageOf(edited.value));
const canvasShapes = computed(() => canvasShapesOf(edited.value));
// RenderSpec §5.2: the label frames a stock lays across the page, in row-major
// order, and the page they sit on.
const sheetFrames = computed(() => sheetFramesOf(edited.value));
const sheetPage = computed(() => ({
  width: edited.value?.page?.width ?? 0,
  height: edited.value?.page?.height ?? 0,
}));
const sheetRows = computed(() => edited.value?.stock?.rows ?? 0);
const sheetColumns = computed(() => edited.value?.stock?.columns ?? 0);
const sheetOutside = computed(
  () => sheetFrames.value.filter((frame) => frame.outside).length,
);
// The sheet view is offered only for a stock with a valid frame list; otherwise
// the canvas draws the page or one label as it does without the view.
const showSheet = computed(
  () => sheetView.value && canvasPage.value.stock && sheetFrames.value.length > 0,
);

/**
 * The document's layers in drawing order, each with the objects that sit
 * directly in it or in one of its groups.
 */
const groups = computed(() =>
  (edited.value?.layers ?? []).map((layer, index) => {
    const key = layer.id ?? `layers[${index}]`;
    return {
      key,
      index,
      layer,
      entries: entries.value.filter((entry) => entry.layerId === key),
    };
  }),
);

/** The document's layers in drawing order. */
const layers = computed(() => edited.value?.layers ?? []);

/** The layer the properties panel shows, or null when it shows an object. */
const layer = computed(() =>
  selectedLayer.value === null ? null : (layers.value[selectedLayer.value] ?? null),
);

/** The layers and groups a new object can join, in drawing order. */
const addTargets = computed(() => addTargetsOf(edited.value));

const fields = computed(() => (selected.value ? fieldsFor(selected.value.object.type) : []));

/**
 * The array that holds the selected object, and the place it holds it in, so the
 * screen knows whether a step would leave the layer or the group.
 */
const slot = computed(() =>
  selected.value ? ownerOf(edited.value, selected.value.path) : null,
);

const canMoveBack = computed(() => (slot.value ? slot.value.index > 0 : false));

const canMoveForward = computed(() =>
  slot.value ? slot.value.index < slot.value.objects.length - 1 : false,
);

/** The places in the document the selected object can move into. */
const moveTargets = computed(() =>
  selected.value ? moveTargetsOf(edited.value, selected.value.path) : [],
);

/** The properties the Add form asks for: the ones the chosen type requires. */
const addFields = computed(() => requiredFieldsFor(addType.value));

/** The assets the open document registers (§7.2). */
const assets = computed(() => assetsOf(edited.value));

/** The fonts the open document registers (§7.1). */
const fonts = computed(() => fontsOf(edited.value));

/** The data rows the open document holds (§4, §10). */
const dataRows = computed(() => dataRowsOf(edited.value));

/** The columns the Add row form asks for: placeholders the content uses, then row keys. */
const dataColumns = computed(() => dataColumnsOf(edited.value));

/** The ids of the assets the open document registers (§8.3). */
const assetIds = computed(() => {
  const assets = Array.isArray(edited.value?.assets) ? edited.value.assets : [];
  return assets.map((asset) => asset.id).filter((id) => typeof id === "string");
});

/** The types the open document lets Add make: an `image` needs a registered asset. */
const addTypes = computed(() => addTypesFor(edited.value));

/** Whether the screen holds a change it can put back, or one it can restore. */
const canUndo = computed(() => undoStack.value.length > 0);
const canRedo = computed(() => redoStack.value.length > 0);

function fieldId(field) {
  return `object-${field.name}`;
}

/** The §9.1 operations an object's `transforms` list may hold. */
const transformTypes = TRANSFORM_TYPES;

/** The numbers the chosen transform operation names. */
const transformFields = computed(() => transformFieldsFor(transformType.value));

/** The `transforms` list the selected object states, in the order it gives. */
const transforms = computed(() => {
  const list = selected.value?.object?.transforms;
  return Array.isArray(list) ? list : [];
});

/**
 * Start the Add transform form's values again: one field per number the chosen
 * operation names, empty except a `matrix`, which starts at the identity.
 */
function resetTransformValues() {
  const values = {};
  for (const field of transformFieldsFor(transformType.value)) {
    values[field.name] = field.value ?? "";
  }
  transformValues.value = values;
  transformNote.value = null;
}

watch(transformType, resetTransformValues, { immediate: true });

/**
 * Start the Add form's values again, one per property the chosen type requires.
 *
 * A required choice starts at its first option, because a required property
 * offers no empty value; the other fields start empty and must be filled.
 */
function resetAddFields() {
  const values = {};
  for (const field of requiredFieldsFor(addType.value)) {
    if (field.kind === "select") {
      values[field.name] = field.options[0];
      continue;
    }
    // A required asset starts at the first asset the document registers, because
    // the form offers the registered ids as choices and no empty one.
    values[field.name] = field.kind === "asset" ? (assetIds.value[0] ?? "") : "";
  }
  addValues.value = values;
  addNote.value = null;
}

watch(addType, resetAddFields, { immediate: true });

/**
 * Read one stored template and its RenderSpec document (API §8.3).
 *
 * `id` is the template to read: the one the form names, or the one a link from
 * another screen named in its query.
 */
async function open(id = templateId.value.trim(), discard = false) {
  if (!id) {
    return;
  }
  // The document on screen holds edits the server does not, so the writer answers
  // before another template replaces them.
  if (dirty.value && !discard) {
    unsaved.value = { kind: "open", id };
    return;
  }
  unsaved.value = null;
  draftOffer.value = null;
  draftNote.value = null;
  draftProblem.value = null;
  templateId.value = id;
  opening.value = true;
  problem.value = null;
  checked.value = null;
  saved.value = null;
  created.value = null;
  requiredNote.value = null;
  editNote.value = null;
  layerNote.value = null;
  sheetNote.value = null;
  assetNote.value = null;
  assetIdDraft.value = "";
  assetSourceDraft.value = "";
  fontFamilyDraft.value = "";
  fontSourceDraft.value = "";
  fontNote.value = null;
  uploadId.value = "";
  uploadFile.value = null;
  dataNote.value = null;
  dataValues.value = {};
  dataNewName.value = "";
  dataNewValue.value = "";
  dataCsv.value = "";
  discardPreview();
  try {
    const template = await request(`/templates/${encodeURIComponent(id)}`);
    edited.value = template.document;
    templateId.value = template.document.id ?? id;
    selected.value = null;
    selectedLayer.value = null;
    dirty.value = false;
    resetHistory();
    // A draft this browser stored for the template offers its edits back, unless
    // the draft matches the stored document, in which case there is nothing to
    // restore and the leftover entry goes.
    const draft = readDraft(templateId.value);
    if (draft) {
      if (JSON.stringify(draft.document) !== JSON.stringify(edited.value)) {
        draftOffer.value = draft;
      } else {
        removeDraft(templateId.value);
      }
    }
    newId.value = "";
    newName.value = `${edited.value.name ?? id} copy`;
    // A new object joins the last layer until the writer names another place.
    const layers = edited.value.layers ?? [];
    addTarget.value = layers.length ? `layers[${layers.length - 1}]` : "";
    addId.value = "";
    // The type on the form may be one this document does not offer: an `image` on a
    // document that registers no asset.
    if (!addTypes.value.includes(addType.value)) {
      addType.value = addTypes.value[0];
    }
    resetAddFields();
    // A stock a link named goes into the document the template just opened.
    if (pendingStock.value) {
      putStock(pendingStock.value);
    }
  } catch (error) {
    problem.value = error;
    edited.value = null;
    resetHistory();
  } finally {
    opening.value = false;
  }
}

/** Open the template the form names. */
function openTemplate() {
  return open(templateId.value.trim());
}

/** The button that answers the unsaved-changes question for what the answer does. */
const unsavedAction = computed(() => {
  if (unsaved.value?.kind === "open") {
    return "Open it and discard the changes";
  }
  if (unsaved.value?.kind === "blank") {
    return "Start blank and discard the changes";
  }
  return "Leave and discard the changes";
});

/**
 * Do what the unsaved-changes question asked: open the template it named, start
 * the blank document, or leave for the place it named, without asking again.
 */
function discardChanges() {
  const question = unsaved.value;
  unsaved.value = null;
  if (!question) {
    return;
  }
  // The writer chose to discard the edits on screen, so the browser draft of them
  // goes too and the next open of that template offers nothing.
  if (edited.value) {
    removeDraft(edited.value.id ?? templateId.value);
  }
  if (question.kind === "open") {
    open(question.id, true);
    return;
  }
  if (question.kind === "blank") {
    writeBlank(question.document);
    return;
  }
  leaveAllowed = true;
  router.push(question.to).finally(() => {
    leaveAllowed = false;
  });
}

/**
 * Start a blank template from the id and name the form holds, or say why the form
 * cannot. A blank template replaces the document on screen, so unsaved changes
 * get the same question another template gets.
 */
function startBlank() {
  const read = readBlankTemplate({ id: blankId.value, name: blankName.value });
  if (read.note) {
    blankNote.value = read.note;
    return;
  }
  blankNote.value = null;
  if (dirty.value) {
    unsaved.value = { kind: "blank", document: read.document };
    return;
  }
  writeBlank(read.document);
}

/**
 * Store a blank document as a template (API §8.3) and edit it, as Open edits a
 * template the server already stores. A refused store keeps the form as the writer
 * typed it and the document on screen as it was.
 */
async function writeBlank(document) {
  unsaved.value = null;
  blanking.value = true;
  problem.value = null;
  checked.value = null;
  saved.value = null;
  created.value = null;
  requiredNote.value = null;
  editNote.value = null;
  layerNote.value = null;
  sheetNote.value = null;
  assetNote.value = null;
  assetIdDraft.value = "";
  assetSourceDraft.value = "";
  fontFamilyDraft.value = "";
  fontSourceDraft.value = "";
  fontNote.value = null;
  uploadId.value = "";
  uploadFile.value = null;
  dataNote.value = null;
  dataValues.value = {};
  dataNewName.value = "";
  dataNewValue.value = "";
  dataCsv.value = "";
  discardPreview();
  try {
    const template = await request("/templates", { method: "POST", body: document });
    edited.value = template.document ?? template;
    templateId.value = edited.value.id ?? document.id;
    selected.value = null;
    selectedLayer.value = null;
    dirty.value = false;
    resetHistory();
    removeDraft(edited.value.id ?? document.id);
    newId.value = "";
    newName.value = `${edited.value.name ?? document.name} copy`;
    const layers = edited.value.layers ?? [];
    addTarget.value = layers.length ? `layers[${layers.length - 1}]` : "";
    addId.value = "";
    if (!addTypes.value.includes(addType.value)) {
      addType.value = addTypes.value[0];
    }
    resetAddFields();
    blankId.value = "";
    blankName.value = "";
    created.value = template;
  } catch (error) {
    problem.value = error;
  } finally {
    blanking.value = false;
  }
}

/** Close the unsaved-changes question and keep the document on screen as it is. */
function keepEditing() {
  unsaved.value = null;
}

// A route change leaves the screen, so it asks the writer first when the document
// on screen holds unsaved changes.
onBeforeRouteLeave((to) => {
  if (!dirty.value) {
    return true;
  }
  if (leaveAllowed) {
    leaveAllowed = false;
    return true;
  }
  unsaved.value = { kind: "leave", to: to.fullPath };
  return false;
});

/** The browser's own question before a tab closes or reloads with unsaved changes. */
function warnBeforeUnload(event) {
  if (!dirty.value) {
    return;
  }
  event.preventDefault();
  event.returnValue = "";
}

window.addEventListener("beforeunload", warnBeforeUnload);

/**
 * Open the template a link named, if one did.
 *
 * The Library links `/editor?template=<id>` for each template it lists, so the
 * editor is reached with a template rather than asking the reader to copy an id
 * the other screen already had. No query opens nothing: the form stays empty.
 */
watch(
  () => route.query.template,
  (id) => {
    if (typeof id === "string" && id.trim()) {
      open(id.trim());
    }
  },
  { immediate: true },
);

/**
 * Put the grid of the stock a link named into the document, if one did.
 *
 * The stocks screen links `/editor?stock=<id>` for each stock it lists, so a writer
 * reaches the editor with that stock chosen rather than copying its id into the
 * sheet form. The stock is read with `GET /v1/stocks/{stock_id}` (API §8.4), and it
 * waits until a document is open, because the grid replaces the page of one.
 */
watch(
  () => route.query.stock,
  async (id) => {
    if (typeof id !== "string" || !id.trim()) {
      return;
    }
    try {
      putStock(await request(`/stocks/${encodeURIComponent(id.trim())}`));
    } catch (error) {
      problem.value = error;
    }
  },
  { immediate: true },
);

watch(selected, (entry) => {
  pointsDraft.value = pointsText(entry?.object?.points);
});

function select(entry) {
  selected.value = entry;
  pointsDraft.value = pointsText(entry?.object?.points);
  selectedLayer.value = null;
  requiredNote.value = null;
  editNote.value = null;
  transformNote.value = null;
  layerNote.value = null;
}

/** Show one layer's properties, by its place in the document's `layers`. */
function selectLayer(index) {
  selected.value = null;
  selectedLayer.value = index;
  requiredNote.value = null;
  editNote.value = null;
  transformNote.value = null;
  layerNote.value = null;
}

/**
 * Select the object a shape on the canvas names, through the path the outline
 * gave it, so the two views always name the same object.
 */
function selectPath(path) {
  const entry = entries.value.find((candidate) => candidate.path === path);
  if (entry) {
    select(entry);
  }
}

/**
 * Remove the selected object from the layer that holds it, or from the group
 * that holds it inside that layer.
 *
 * RenderSpec requires an object's id to be unique in its layer (§11 rule 6) and
 * says nothing else about it: an empty layer and an empty group are valid, so the
 * object goes and the layer and its groups stay. Every answer on screen describes
 * the document before the removal, and the page beside the form rendered the
 * object that is gone, so both go; the change joins the unsaved document.
 */
/**
 * Forget every answer on screen and the page beside the form: each describes the
 * document before an edit, and the edit has just changed it.
 */
function forgetAnswers() {
  problem.value = null;
  checked.value = null;
  saved.value = null;
  created.value = null;
  requiredNote.value = null;
  addNote.value = null;
  editNote.value = null;
  layerNote.value = null;
  transformNote.value = null;
  sheetNote.value = null;
  assetNote.value = null;
  fontNote.value = null;
  dataNote.value = null;
  documentNote.value = null;
  draftNote.value = null;
  historyNote.value = null;
  discardPreview();
}

/** The saved time of the offered draft, in the browser's own date and time format. */
const draftSavedAt = computed(() => {
  const savedAt = draftOffer.value?.saved_at;
  if (!savedAt) {
    return "";
  }
  const date = new Date(savedAt);
  return Number.isNaN(date.getTime()) ? savedAt : date.toLocaleString();
});

/**
 * Put the offered draft back on the screen.
 *
 * The stored template stays the saved baseline, so the restored document is
 * marked unsaved until Save stores it. The history starts again at the draft,
 * because the draft may be older than the changes the screen held; the draft
 * stays in the browser until it is saved, discarded or changed.
 */
function restoreDraft() {
  const offer = draftOffer.value;
  draftOffer.value = null;
  if (!offer || !edited.value) {
    return;
  }
  edited.value = JSON.parse(JSON.stringify(offer.document));
  selected.value = null;
  selectedLayer.value = null;
  previewRow.value = "";
  sheetView.value = false;
  pointsDraft.value = "";
  const layers = edited.value.layers ?? [];
  addTarget.value = layers.length ? `layers[${layers.length - 1}]` : "";
  if (!addTypes.value.includes(addType.value)) {
    addType.value = addTypes.value[0];
  }
  resetAddFields();
  undoStack.value = [];
  redoStack.value = [];
  gestureBase = null;
  historyDoc = JSON.stringify(edited.value);
  dirty.value = historyDoc !== savedDoc;
  forgetAnswers();
  draftNote.value =
    "Restored the draft saved in this browser. Save stores it in the template.";
}

/** Throw the offered draft away and remove it from this browser's storage. */
function discardDraft() {
  const offer = draftOffer.value;
  draftOffer.value = null;
  if (!offer) {
    return;
  }
  removeDraft(offer.id ?? edited.value?.id ?? templateId.value);
  draftNote.value =
    "Discarded the draft saved in this browser. The template on screen is the stored one.";
  draftProblem.value = null;
}

/**
 * Write the document name the form holds (§4.1).
 *
 * §4 requires every document to state a name, so an empty or blank name is
 * refused and the field shows the stored one again. The name is kept as typed,
 * so a space between words stays, and the heading above the form follows it.
 */
function setDocumentName(event) {
  if (!edited.value) {
    return;
  }
  const read = readDocumentName(event.target.value);
  if (read.note) {
    event.target.value = edited.value.name ?? "";
    documentNote.value = read.note;
    return;
  }
  if (edited.value.name === read.name) {
    return;
  }
  edited.value.name = read.name;
  documentChanged(`Renamed the document to ${read.name}. Save stores the change.`);
}

/**
 * Write the document description the form holds (§4.1).
 *
 * §4 holds the description as optional, so clearing the field removes the
 * property rather than storing an empty string.
 */
function setDocumentDescription(event) {
  if (!edited.value) {
    return;
  }
  const raw = event.target.value;
  if (raw === "") {
    if (edited.value.description === undefined) {
      return;
    }
    delete edited.value.description;
    documentChanged("Removed the document description. Save stores the change.");
    return;
  }
  if (edited.value.description === raw) {
    return;
  }
  edited.value.description = raw;
  documentChanged("Changed the document description. Save stores the change.");
}

/**
 * Write one enumerated output option from the form (§4.2), or remove it when the
 * empty choice is taken so the default applies.
 */
function setOutputChoice(field, event) {
  if (!edited.value) {
    return;
  }
  const read = readOutputChoice(field, event.target.value);
  if (read.note) {
    event.target.value = edited.value.output?.[field] ?? "";
    documentNote.value = read.note;
    return;
  }
  if (edited.value.output?.[field] === read.value) {
    return;
  }
  setOutputValue(edited.value, field, read.value);
  documentChanged(
    read.value === undefined
      ? `Cleared the output ${field}, so the default applies. Save stores the change.`
      : `Set the output ${field} to ${read.value}. Save stores the change.`,
  );
}

/**
 * Write the output resolution from the form (§4.2), or remove it when the field
 * is cleared so the default of 300 dpi applies. A value the schema rejects keeps
 * the stored number and the form says why.
 */
function setOutputDpi(event) {
  if (!edited.value) {
    return;
  }
  const raw = event.target.value;
  if (raw === "") {
    if (edited.value.output?.resolution_dpi === undefined) {
      return;
    }
    setOutputValue(edited.value, "resolution_dpi", undefined);
    documentChanged(
      "Cleared the output resolution, so the default of 300 dpi applies. Save stores the change.",
    );
    return;
  }
  const read = readOutputDpi(raw);
  if (read.note) {
    event.target.value = edited.value.output?.resolution_dpi ?? "";
    documentNote.value = read.note;
    return;
  }
  if (edited.value.output?.resolution_dpi === read.value) {
    return;
  }
  setOutputValue(edited.value, "resolution_dpi", read.value);
  documentChanged(
    `Set the output resolution to ${read.value} dpi. Save stores the change.`,
  );
}

/**
 * Write one boolean output option from its checkbox (§4.2).
 *
 * Both boolean options default to true, so an unchecked box stores `false` and a
 * checked box removes the property again, which puts the default back in force.
 */
function setOutputFlag(field, event) {
  if (!edited.value) {
    return;
  }
  if (event.target.checked) {
    if (edited.value.output?.[field] === undefined) {
      return;
    }
    setOutputValue(edited.value, field, undefined);
    documentChanged(
      `Cleared the output ${field}, so the default of true applies. Save stores the change.`,
    );
    return;
  }
  if (edited.value.output?.[field] === false) {
    return;
  }
  setOutputValue(edited.value, field, false);
  documentChanged(`Set the output ${field} to false. Save stores the change.`);
}

/**
 * Mark the document unsaved after a change to its name, description or output
 * options, and say what changed.
 */
function documentChanged(note) {
  forgetAnswers();
  dirty.value = true;
  documentNote.value = note;
}

/**
 * Forget every answer and show nothing in the panel, after a layer edit moved the
 * places its objects sit in.
 *
 * A layer's objects sit at paths that name the layer's place, so a layer that moves
 * or goes moves the path of every object it holds. No object stays selected, and the
 * Add form names the last layer again, as it does when a template opens.
 */
function layerChanged(note) {
  forgetAnswers();
  selected.value = null;
  addTarget.value = layers.value.length
    ? `layers[${layers.value.length - 1}]`
    : "";
  dirty.value = true;
  layerNote.value = note;
}

/**
 * Add an empty layer at the top of the drawing order and select it, so the writer
 * names it and fills it with the Add form.
 *
 * RenderSpec draws the layers in the order the array holds them, the first as the
 * background and the last over it (§6 rule 2), so a new layer joins the end of the
 * array. Its id and name are the ones `addLayer()` gives, and the panel renames it.
 */
function appendLayer() {
  const added = addLayer(edited.value);
  if (!added) {
    return;
  }
  selectedLayer.value = added.index;
  layerChanged(
    `Added the layer ${added.layer.name} at the top of the drawing order. Save stores the change.`,
  );
}

/**
 * Write the name the layer panel's Name field carries.
 *
 * RenderSpec requires a name for every layer (§6 rule 3), so a field with nothing
 * in it keeps the stored name rather than making a layer the server must reject.
 */
function renameLayerName(event) {
  const found = layer.value;
  if (!found) {
    return;
  }
  const value = event.target.value;
  if (value === found.name) {
    return;
  }
  if (value.trim() === "") {
    event.target.value = found.name ?? "";
    layerNote.value = "RenderSpec requires a name for every layer, so the editor keeps its value.";
    return;
  }
  const before = found.name;
  found.name = value;
  event.target.value = value;
  layerChanged(`Renamed the layer ${before} to ${value}. Save stores the change.`);
}

/**
 * Write the id the layer panel's ID field carries.
 *
 * RenderSpec holds a layer's `id` as a string and keeps it unique in the document
 * (§6 rule 3, §11 rule 6), so an empty id and one another layer holds are refused
 * and the field keeps the stored id. The layer keeps its place, so the objects it
 * holds stay where they are.
 */
function renameLayerId(event) {
  const found = layer.value;
  if (!found) {
    return;
  }
  const value = event.target.value.trim();
  if (value === found.id) {
    event.target.value = found.id ?? "";
    return;
  }
  if (value === "") {
    event.target.value = found.id ?? "";
    layerNote.value = "RenderSpec requires an id for every layer, so the editor keeps its value.";
    return;
  }
  if (layerIdsOf(edited.value).some((id) => id === value && id !== found.id)) {
    event.target.value = found.id ?? "";
    layerNote.value = `The document already holds a layer with the id ${value}.`;
    return;
  }
  const before = found.id;
  found.id = value;
  event.target.value = value;
  layerChanged(`Renamed the layer ${before} to ${value}. Save stores the change.`);
}

/**
 * Hide or show the layer the panel shows.
 *
 * RenderSpec §6 rule 3 draws none of a layer's objects when `visible` is false, so
 * the property is written false to hide and removed to show, because a layer that
 * states nothing is drawn. The canvas drops the objects of a hidden layer as it
 * drops a hidden object.
 */
function setLayerVisible(event) {
  const found = layer.value;
  if (!found) {
    return;
  }
  if (event.target.checked) {
    delete found.visible;
    layerChanged(`Showing the layer ${found.name}. Save stores the change.`);
    return;
  }
  found.visible = false;
  layerChanged(
    `Hid the layer ${found.name}, so the renderer draws none of its objects. Save stores the change.`,
  );
}

/**
 * Write the opacity the layer panel's field carries.
 *
 * RenderSpec holds `opacity` from 0 to 1 and multiplies it down to every object in
 * the layer (§6 rule 3). A number outside that range is refused and the field keeps
 * the stored value, so the document stays one the server accepts. A layer that
 * states no opacity draws at 1, so an empty field removes the property.
 */
function setLayerOpacity(event) {
  const found = layer.value;
  if (!found) {
    return;
  }
  const raw = event.target.value;
  const stated = typeof found.opacity === "number" ? found.opacity : 1;
  if (raw === "") {
    event.target.value = "1";
    if (found.opacity === undefined) {
      return;
    }
    delete found.opacity;
    layerChanged(
      `A layer that states no opacity draws at 1. Save stores the change.`,
    );
    return;
  }
  const value = Number(raw);
  if (!Number.isFinite(value) || value < 0 || value > 1) {
    event.target.value = String(stated);
    layerNote.value = "RenderSpec holds a layer's opacity from 0 to 1, so the editor keeps its value.";
    return;
  }
  if (found.opacity === value) {
    return;
  }
  found.opacity = value;
  layerChanged(
    `Set the opacity of the layer ${found.name} to ${value}. Save stores the change.`,
  );
}

/**
 * Move the layer the panel shows one place in the drawing order, over the whole
 * page.
 *
 * RenderSpec draws the layers in the order the array holds them, the first as the
 * background and the last over it (§6 rule 2), so the array is the order of the
 * whole page. The layer keeps the objects it holds; their paths move with it, so no
 * object stays selected.
 */
function moveLayerBy(step) {
  const index = selectedLayer.value;
  const found = layer.value;
  if (index === null || !found) {
    return;
  }
  if (!moveLayer(edited.value, index, step)) {
    return;
  }
  selectedLayer.value = index + step;
  layerChanged(
    `Moved the layer ${found.name} ${step < 0 ? "back" : "forward"} one place in the drawing order. Save stores the change.`,
  );
}

/**
 * Remove the layer the panel shows, with the objects it holds.
 *
 * RenderSpec requires at least one layer (`minItems: 1` in the schema), so the last
 * layer stays and the screen says why. A layer that goes takes every object inside
 * it, a group's children counted, so the screen names how many went.
 */
function deleteLayer() {
  const index = selectedLayer.value;
  const found = layer.value;
  if (index === null || !found) {
    return;
  }
  if (layers.value.length <= 1) {
    layerNote.value =
      "RenderSpec requires at least one layer, so the editor keeps the last one.";
    return;
  }
  const layerId = found.id ?? `layers[${index}]`;
  const count = entries.value.filter((entry) => entry.layerId === layerId).length;
  if (!removeLayer(edited.value, index)) {
    return;
  }
  selectedLayer.value = null;
  layerChanged(
    `Removed the layer ${found.name} and the ${count} ${count === 1 ? "object" : "objects"} it held. Save stores the change.`,
  );
}

/**
 * Copy the selected object beside itself, in the same layer or group, with a new
 * id, 2 mm right and down.
 *
 * `duplicateObject()` gives the copy and every child of a copied group a new id
 * the layer does not hold (§11 rule 6), puts the copy right after the object in
 * the same place (§8.1), and offsets it so both can be seen and selected. The copy
 * is selected so its properties open, and the change joins the unsaved document as
 * any other edit does.
 */
function duplicateSelected() {
  if (!selected.value) {
    return;
  }
  const original = selected.value.object;
  const copied = duplicateObject(edited.value, selected.value.path);
  if (!copied) {
    return;
  }
  forgetAnswers();
  dirty.value = true;
  selected.value = entries.value.find((entry) => entry.path === copied.path) ?? null;
  editNote.value = `Duplicated ${original.id} as ${copied.copy.id} at x ${copied.copy.x}, y ${copied.copy.y} mm. Save stores the change.`;
}

function deleteObject() {
  if (!selected.value) {
    return;
  }
  const id = selected.value.object.id;
  if (!removeObject(edited.value, selected.value.path)) {
    return;
  }
  selected.value = null;
  forgetAnswers();
  dirty.value = true;
  editNote.value = `Removed ${id} from the document. Save stores the change.`;
}

/**
 * Move the selected object one place in the array that holds it: earlier in
 * drawing order (under the object before it) or later (over the object after it).
 *
 * RenderSpec draws a layer's objects, and a group's children, in the order the
 * array holds them (§8.1). The object stays in its layer or group, so the move
 * changes drawing order only. Its path changes with its place, so the screen
 * selects it again by identity. Every answer on screen and the preview page
 * describe the document before the move, so both go; the change joins the
 * unsaved document.
 */
function move(step) {
  if (!selected.value) {
    return;
  }
  const object = selected.value.object;
  const depth = selected.value.path.match(/objects\[/g)?.length ?? 1;
  if (!moveObject(edited.value, selected.value.path, step)) {
    return;
  }
  forgetAnswers();
  selected.value = entries.value.find((entry) => entry.object === object) ?? null;
  dirty.value = true;
  const place = depth > 1 ? "its group" : "the layer";
  const way = step < 0 ? "one place back in" : "one place forward in";
  editNote.value = `Moved ${object.id} ${way} ${place}. Save stores the change.`;
}

/**
 * Move the selected object into the layer or group the field names, or out to a
 * layer.
 *
 * The field offers every place in the document that can hold the object (§6,
 * §8.2.12), so the object can join another layer, a group of another layer, or the
 * layer it sits in. It joins the end of that place's array, so it draws over the
 * objects already there (§8.1). The field goes back to its empty choice at once, so
 * it never shows a place the object has left. Every answer on screen and the preview
 * page describe the document before the move, so both go; the change joins the
 * unsaved document.
 */
function moveInto(event) {
  const placePath = event.target.value;
  event.target.value = "";
  if (!selected.value || !placePath) {
    return;
  }
  const object = selected.value.object;
  const ownLayer = selected.value.layerId;
  const place = moveObjectTo(edited.value, selected.value.path, placePath);
  if (!place) {
    return;
  }
  forgetAnswers();
  selected.value = entries.value.find((entry) => entry.object === object) ?? null;
  dirty.value = true;
  let where;
  if (place.holder.type === "group") {
    where = `into the group ${place.name}`;
  } else if (place.layerId === ownLayer) {
    where = `out to the layer ${place.name}`;
  } else {
    where = `into the layer ${place.name}`;
  }
  editNote.value = `Moved ${object.id} ${where}. Save stores the change.`;
}

function toNumber(value) {
  return typeof value === "number" && Number.isFinite(value) ? value : 0;
}

/** Two decimal places: a length in millimetres, an angle or a scale. */
function round2(value) {
  return Math.round(value * 100) / 100;
}

/**
 * Add the transform the form names to the selected object's `transforms` list.
 *
 * RenderSpec composes the list in the order it holds (§9.1), so the entry joins at
 * the end: the object's own rotation and scale stay first, and each later entry
 * works on what the earlier ones left. The entry is made only from the numbers the
 * schema accepts for its type, so the list cannot put the document in a state the
 * server must reject, and the canvas draws the list as it stands. The change joins
 * the unsaved document as any other edit does.
 */
function addTransform() {
  if (!selected.value) {
    return;
  }
  const { operation, note } = readTransform(transformType.value, transformValues.value);
  if (!operation) {
    transformNote.value = note;
    return;
  }
  const object = selected.value.object;
  forgetAnswers();
  const list = Array.isArray(object.transforms) ? object.transforms : [];
  list.push(operation);
  object.transforms = list;
  dirty.value = true;
  editNote.value = `Added ${describeTransform(operation)} to ${object.id}. Save stores the change.`;
}

/**
 * Remove one entry from the selected object's `transforms` list. An object that
 * states no entry holds no list, so the property goes when its last entry does, as
 * the panel removes any optional property it clears.
 */
function removeTransform(at) {
  if (!selected.value) {
    return;
  }
  const object = selected.value.object;
  const list = Array.isArray(object.transforms) ? object.transforms : [];
  if (at < 0 || at >= list.length) {
    return;
  }
  const [removed] = list.splice(at, 1);
  if (list.length === 0) {
    delete object.transforms;
  }
  forgetAnswers();
  dirty.value = true;
  editNote.value = `Removed ${describeTransform(removed)} from ${object.id}. Save stores the change.`;
}

/**
 * Remove the data row at `index` from the document (§4, §10).
 *
 * The rows after it keep their order and the screen forgets a chosen preview
 * row, because its place in the list would name another record. The change joins
 * the unsaved document, and the page and every answer on screen go.
 */
function dropDataRow(at) {
  if (!edited.value || !removeDataRow(edited.value, at)) {
    return;
  }
  previewRow.value = "";
  forgetAnswers();
  dirty.value = true;
  dataNote.value = `Removed data row ${at + 1}. Save stores the change.`;
}

/**
 * Add one data row from the form (§4, §10).
 *
 * When the document names variables or holds keys, the form asks for one value
 * per column and the row takes them all. A document with no column asks for the
 * first variable name and its value, so a row starts with the one key the writer
 * names. Every value is text, which §4 accepts as a record value.
 */
function addDataRowEntry() {
  if (!edited.value) {
    return;
  }
  let values;
  if (dataColumns.value.length) {
    values = {};
    for (const column of dataColumns.value) {
      values[column] = String(dataValues.value[column] ?? "");
    }
  } else {
    const name = dataNewName.value.trim();
    if (!name) {
      dataNote.value = "Name the variable this row holds, such as name for {{name}}.";
      return;
    }
    if (/[{}]/.test(name)) {
      dataNote.value = "A variable name cannot hold { or }.";
      return;
    }
    values = { [name]: String(dataNewValue.value ?? "") };
  }
  addDataRow(edited.value, values);
  dataValues.value = {};
  dataNewName.value = "";
  dataNewValue.value = "";
  forgetAnswers();
  dirty.value = true;
  dataNote.value = `Added data row ${dataRows.value.length}: ${describeDataRow(values)}. Save stores the change.`;
}

/**
 * Replace the document's data rows with the CSV the form holds (§4, §10).
 *
 * `readDataCsv()` reads the header and the records and refuses text the
 * document cannot hold, so a refused import leaves the rows as they were. An
 * import replaces the rows and clears the chosen preview row; Undo puts the old
 * rows back in one step.
 */
function importDataCsv() {
  if (!edited.value) {
    return;
  }
  const read = readDataCsv(dataCsv.value);
  if (read.note) {
    dataNote.value = read.note;
    return;
  }
  setDataRows(edited.value, read.rows);
  dataCsv.value = "";
  dataValues.value = {};
  previewRow.value = "";
  forgetAnswers();
  dirty.value = true;
  dataNote.value = `Imported ${read.rows.length} ${read.rows.length === 1 ? "data row" : "data rows"} from CSV. Save stores the change.`;
}

/** Remember the data row the Preview button and the live preview render. */
function choosePreviewRow(event) {
  previewRow.value = event.target.value;
}

/** Remove an asset from the document's registry (§7.2) when no image names it. */
function dropAsset(id) {
  if (!edited.value) {
    return;
  }
  const removed = removeAsset(edited.value, id);
  if (removed.note) {
    assetNote.value = removed.note;
    return;
  }
  forgetAnswers();
  dirty.value = true;
  assetNote.value = `Removed the asset ${id} from the registry. Save stores the change.`;
}

/**
 * Add an entry to the document's `assets` registry from the form (§7.2).
 *
 * The entry carries the id, type and source the form names, so the writer points
 * it at a URL, a path or a data URI. `readAsset()` refuses an empty id, an id the
 * registry already holds, an empty source and a type RenderSpec does not publish,
 * so the form cannot make a registry the server must reject.
 */
function addAssetEntry() {
  if (!edited.value) {
    return;
  }
  const read = readAsset(
    { id: assetIdDraft.value, type: assetTypeDraft.value, source: assetSourceDraft.value },
    assets.value,
  );
  if (read.note) {
    assetNote.value = read.note;
    return;
  }
  addAsset(edited.value, read.asset);
  assetIdDraft.value = "";
  assetSourceDraft.value = "";
  forgetAnswers();
  dirty.value = true;
  assetNote.value = `Added the asset ${read.asset.id} (${read.asset.type}) to the registry. Save stores the change.`;
}

/** Remove one variant of a font family from the registry (§7.1). */
function dropFontVariant(family, index) {
  if (!edited.value) {
    return;
  }
  const entry = fonts.value.find((font) => font?.family === family);
  const variant = Array.isArray(entry?.variants) ? entry.variants[index] : null;
  const removed = removeFontVariant(edited.value, family, index);
  if (removed.note) {
    fontNote.value = removed.note;
    return;
  }
  forgetAnswers();
  dirty.value = true;
  const which = variant
    ? `the ${variant.style} ${variant.weight} variant of `
    : "";
  fontNote.value = `Removed ${which}${family} from the registry. Save stores the change.`;
}

/**
 * Add one variant to the document's `fonts` registry from the form (§7.1).
 *
 * The variant joins the family the registry already names, or starts a new family
 * when it names none. `readFontVariant()` refuses an empty family, an empty
 * source, a style or weight RenderSpec does not publish and a variant the family
 * already holds, so the form cannot make a registry the server must reject.
 */
function addFontEntry() {
  if (!edited.value) {
    return;
  }
  const read = readFontVariant(
    {
      family: fontFamilyDraft.value,
      style: fontStyleDraft.value,
      weight: fontWeightDraft.value,
      source: fontSourceDraft.value,
    },
    fonts.value,
  );
  if (read.note) {
    fontNote.value = read.note;
    return;
  }
  addFont(edited.value, read.family, read.variant);
  fontFamilyDraft.value = "";
  fontSourceDraft.value = "";
  forgetAnswers();
  dirty.value = true;
  fontNote.value = `Added the ${read.variant.style} ${read.variant.weight} variant of ${read.family} to the registry. Save stores the change.`;
}

/** Hold the file the writer chose in the upload form. */
function chooseAssetFile(event) {
  uploadFile.value = event.target.files?.[0] ?? null;
}

/**
 * Upload a file through API §8.6 and put the stored asset in the registry (§7.2).
 *
 * `POST /v1/assets` stores the bytes and answers the `ast_` id, the content type and
 * the content URL. The registry entry takes the id the form names, the type the
 * media type maps to and the URL the server published, so an `image` object can
 * name it and Save stores a reference to the upload. A file the server stores as
 * another media type — a font, say — is not an image asset, so the registry stays
 * as it was and the note names the stored type.
 */
async function uploadAsset() {
  if (!edited.value) {
    return;
  }
  const file = uploadFile.value;
  if (!file) {
    assetNote.value = "Choose a file to upload.";
    return;
  }
  const id = uploadId.value.trim();
  if (!id) {
    assetNote.value = "Name the id the registry gives the uploaded asset.";
    return;
  }
  if (assets.value.some((asset) => asset?.id === id)) {
    assetNote.value = `The document already holds an asset with the id ${id}.`;
    return;
  }
  uploading.value = true;
  assetNote.value = null;
  problem.value = null;
  try {
    const form = new FormData();
    form.append("file", file);
    const stored = await request("/assets", { method: "POST", body: form });
    const type = assetTypeOf(stored?.content_type);
    if (!type) {
      assetNote.value = `The server stored the asset ${stored?.id ?? ""} as ${stored?.content_type ?? "another type"}. RenderSpec §7.2 registers only svg, png and jpeg assets, so the registry is unchanged.`;
      return;
    }
    const read = readAsset(
      {
        id,
        type,
        source: stored.url || `/v1/assets/${encodeURIComponent(stored.id)}/content`,
      },
      assets.value,
    );
    if (read.note) {
      assetNote.value = read.note;
      return;
    }
    addAsset(edited.value, read.asset);
    uploadFile.value = null;
    uploadId.value = "";
    if (assetFileInput.value) {
      assetFileInput.value.value = "";
    }
    forgetAnswers();
    dirty.value = true;
    assetNote.value = `Uploaded ${stored.name ?? file.name} as ${stored.id} and registered it as ${read.asset.id} (${read.asset.type}). Save stores the document.`;
  } catch (error) {
    problem.value = error;
  } finally {
    uploading.value = false;
  }
}

/**
 * The side of a handle, in the object's own millimetres, so a handle stays inside a
 * small object as well as a large one.
 */
function handleSideOf(shape) {
  return Math.max(0.3, Math.min(2, Math.min(shape.box.width, shape.box.height) / 4));
}

/** The resize handle: a square at the bottom-right corner of the box. */
function handleOf(shape) {
  const side = handleSideOf(shape);
  return {
    x: shape.box.x + shape.box.width - side / 2,
    y: shape.box.y + shape.box.height - side / 2,
    width: side,
    height: side,
  };
}

/**
 * The scale handle: a square inside the bottom-right corner, set back along the
 * box's diagonal, so it never covers the resize handle at that corner.
 */
function scaleHandleOf(shape) {
  const side = handleSideOf(shape);
  const set = side * 1.5 + side / 2;
  return {
    x: shape.box.x + shape.box.width - set,
    y: shape.box.y + shape.box.height - set,
    width: side,
    height: side,
  };
}

/**
 * The turn handle: a circle just inside the middle of the box's top edge, so it
 * stays on the page and inside the box it belongs to.
 */
function turnHandleOf(shape) {
  const side = handleSideOf(shape);
  const radius = side / 2;
  return {
    cx: shape.box.x + shape.box.width / 2,
    cy: shape.box.y + radius + side * 0.75,
    r: radius,
  };
}

/** §8.1: the scale an object states, which the document leaves out when it is one. */
function scaleOf(object, name) {
  return typeof object[name] === "number" && Number.isFinite(object[name]) ? object[name] : 1;
}

/** An angle difference folded into (−180, 180], so a turn takes the short way. */
function wrapDegrees(value) {
  let angle = value % 360;
  if (angle > 180) {
    angle -= 360;
  }
  if (angle <= -180) {
    angle += 360;
  }
  return angle;
}

/** The page point a pointer event names, in millimetres. */
function pagePointOf(event, rect) {
  return {
    x: (event.clientX - rect.left) * (canvasPage.value.width / rect.width),
    y: (event.clientY - rect.top) * (canvasPage.value.height / rect.height),
  };
}

/**
 * A pointer event in the millimetres of the object's parent and from its anchor:
 * the space a turn and a scale are measured in.
 *
 * The parent's matrix starts at its own origin on the page, so the parent's place
 * comes off the pointer before the anchor does: a group that does not sit at the
 * page origin would otherwise be measured about the wrong point.
 */
function pointInParent(event, rect, parent, anchor) {
  const point = pagePointOf(event, rect);
  const { a, b, c, d } = parent;
  const det = a * d - b * c;
  if (!det) {
    return null;
  }
  const x = point.x - toNumber(parent.e);
  const y = point.y - toNumber(parent.f);
  return {
    x: (d * x - c * y) / det - anchor.x,
    y: (a * y - b * x) / det - anchor.y,
  };
}

/**
 * A pointer event in the frame the object's own `scale_x` and `scale_y` stretch, and
 * from its anchor: the space a scale is measured in. RenderSpec turns an object about
 * its anchor (§9), so the parent point is turned back through that rotation.
 */
function pointInOwnAxes(event, rect, parent, anchor, rotation) {
  const point = pointInParent(event, rect, parent, anchor);
  if (!point) {
    return null;
  }
  const angle = (toNumber(rotation) * Math.PI) / 180;
  const cos = Math.cos(angle);
  const sin = Math.sin(angle);
  return { x: cos * point.x + sin * point.y, y: cos * point.y - sin * point.x };
}

/** The angle, in degrees, from the anchor to a point in the parent's axes. */
function angleOf(point) {
  return (Math.atan2(point.y, point.x) * 180) / Math.PI;
}

/**
 * Start a gesture on the shape the pointer pressed.
 *
 * Four gestures share this start: a press on a figure moves it, and a press on one
 * of its handles resizes, turns or scales it. Each reads the page's size on screen
 * once, so a later pointer move can turn pixels into millimetres, and each ends the
 * same way. `when` says whether this shape may start the gesture, `handle` marks a
 * press on a handle — the figure's own move must not read it too — and `part` gives
 * what the gesture needs, or `null` when the press names nothing it can work on.
 */
function startGesture(ref, shape, event, { when, handle = false, part } = {}) {
  if (busy.value || (when && !when())) {
    return;
  }
  if (handle) {
    event.stopPropagation?.();
  }
  swallowClick = false;
  selectPath(shape.path);
  const entry = entries.value.find((candidate) => candidate.path === shape.path);
  const svg = event.currentTarget.closest?.("svg");
  const rect = svg?.getBoundingClientRect?.();
  if (!entry || !rect?.width || !rect?.height) {
    return;
  }
  const state = part ? part(entry, rect) : {};
  if (!state) {
    return;
  }
  // A gesture is one undo step: its snapshot waits until the gesture ends.
  gestureBase = historyDoc;
  ref.value = {
    path: shape.path,
    pointer: event.pointerId,
    screenX: event.clientX,
    screenY: event.clientY,
    rect,
    moved: false,
    ...state,
  };
  try {
    event.currentTarget.setPointerCapture?.(event.pointerId);
  } catch {
    // A pointer the browser does not track leaves the move to the element itself.
  }
  event.preventDefault?.();
}

/**
 * Carry a gesture on: find the object it changes, and let the gesture apply what
 * the pointer asks for. The first change joins the unsaved document; a press that
 * has changed nothing yet leaves the object alone, so a click only selects.
 */
function stepGesture(ref, event, apply) {
  const state = ref.value;
  if (!state) {
    return;
  }
  const entry = entries.value.find((candidate) => candidate.path === state.path);
  if (!entry) {
    ref.value = null;
    return;
  }
  if (!apply(state, entry, event) || state.moved) {
    return;
  }
  state.moved = true;
  forgetAnswers();
  dirty.value = true;
}

/**
 * Finish a gesture, and say what it did to the object when it changed it. The
 * click a browser sends after a gesture would select the object again and drop
 * that note, so the click is swallowed.
 */
function endGesture(ref, note) {
  const state = ref.value;
  ref.value = null;
  if (gestureBase !== null) {
    const base = gestureBase;
    gestureBase = null;
    if (state?.moved && edited.value) {
      pushHistory(base, JSON.stringify(edited.value));
    }
  }
  if (!state?.moved) {
    return;
  }
  swallowClick = true;
  const entry = entries.value.find((candidate) => candidate.path === state.path);
  if (entry) {
    editNote.value = note(entry, state);
  }
}

/** The distance the pointer travelled since the press, in the page's millimetres. */
function travelOf(state, event) {
  return {
    dx: (event.clientX - state.screenX) * (canvasPage.value.width / state.rect.width),
    dy: (event.clientY - state.screenY) * (canvasPage.value.height / state.rect.height),
  };
}

/**
 * A distance on the page turned back through a linear map to the millimetres of
 * the object's own axes, or `null` when the map collapses them (§9).
 */
function backThrough(matrix, dx, dy) {
  const { a, b, c, d } = matrix;
  const det = a * d - b * c;
  if (!det) {
    return null;
  }
  return { x: (d * dx - c * dy) / det, y: (a * dy - b * dx) / det };
}

/**
 * Start dragging the shape the pointer pressed.
 *
 * The move starts when the pointer has left the spot it pressed, so a click still
 * only selects.
 */
function startDrag(shape, event) {
  startGesture(drag, shape, event, {
    when: () => shape.parent,
    part: (entry) => ({
      x: toNumber(entry.object.x),
      y: toNumber(entry.object.y),
      parent: shape.parent,
    }),
  });
}

/**
 * Move the dragged object by the distance the pointer travelled, measured in the
 * millimetres of the layer or group that holds it.
 *
 * RenderSpec maps an object's own millimetres to the page through the transforms of
 * its ancestors (§9), so a drag inside a turned or scaled group divides the
 * distance by that matrix and keeps the object under the pointer. `x` and `y` are
 * the object's own offsets, so this edit changes no other property.
 */
function onDrag(event) {
  stepGesture(drag, event, (state, entry) => {
    const { dx, dy } = travelOf(state, event);
    if (!state.moved && Math.abs(dx) < 0.1 && Math.abs(dy) < 0.1) {
      return false;
    }
    const own = backThrough(state.parent, dx, dy);
    if (!own) {
      return false;
    }
    entry.object.x = round2(state.x + own.x);
    entry.object.y = round2(state.y + own.y);
    return true;
  });
}

/** Finish a drag, and say where the object now sits when it moved. */
function endDrag() {
  endGesture(drag, (entry) => {
    const { id, x, y } = entry.object;
    return `Moved ${id} to x ${x}, y ${y} mm. Save stores the change.`;
  });
}

/**
 * Start resizing the selected object from the handle at its bottom-right corner.
 *
 * The handle sits inside the shape's figure, so the press is stopped before the
 * figure's drag reads it: a press on the handle resizes instead of moving.
 */
function startResize(shape, event) {
  const fields = resizeFieldsOf(shape.type);
  startGesture(resize, shape, event, {
    handle: true,
    when: () => shape.box && shape.page && fields,
    part: (entry) => ({
      sizes: fields.map((name) => toNumber(entry.object[name])),
      fields,
      page: shape.page,
    }),
  });
}

/**
 * Change the resized object's size by the distance the pointer travelled, in the
 * object's own millimetres.
 *
 * RenderSpec maps an object's own millimetres to the page through its own rotation
 * and scale and those of its ancestors (§9), so the distance on the page is turned
 * back through that whole matrix: in a turned or scaled group the corner under the
 * handle stays under the pointer. A type whose size is one number — a `circle`'s
 * `r` and a `qrcode`'s `size` — takes the mean of the two distances, so the handle
 * answers the same along either axis. The size never goes below `MIN_SIZE`, so the
 * document keeps a size the schema accepts.
 */
function onResize(event) {
  stepGesture(resize, event, (state, entry) => {
    const { dx, dy } = travelOf(state, event);
    if (!state.moved && Math.abs(dx) < 0.1 && Math.abs(dy) < 0.1) {
      return false;
    }
    const own = backThrough(state.page, dx, dy);
    if (!own) {
      return false;
    }
    const [first, second] = state.fields;
    if (second) {
      entry.object[first] = round2(Math.max(MIN_SIZE, state.sizes[0] + own.x));
      entry.object[second] = round2(Math.max(MIN_SIZE, state.sizes[1] + own.y));
    } else {
      const mean = (own.x + own.y) / 2;
      entry.object[first] = round2(Math.max(MIN_SIZE, state.sizes[0] + mean));
    }
    return true;
  });
}

/** Finish a resize, and say what size the object now has when it changed. */
function endResize() {
  endGesture(resize, (entry, state) => {
    const sizes = state.fields.map((name) => `${name} ${entry.object[name]}`).join(", ");
    return `Resized ${entry.object.id} to ${sizes} mm. Save stores the change.`;
  });
}

/**
 * Start turning the selected object from the round handle on its box.
 *
 * RenderSpec turns an object clockwise about its own anchor (§9), so the screen
 * reads the angle the pointer takes about that anchor, in the space of the layer or
 * group that holds the object, and adds the short way round to the rotation the
 * object already has.
 */
function startTurn(shape, event) {
  startGesture(turn, shape, event, {
    handle: true,
    when: () => shape.box && shape.parent,
    part: (entry, rect) => {
      const anchor = { x: toNumber(entry.object.x), y: toNumber(entry.object.y) };
      const point = pointInParent(event, rect, shape.parent, anchor);
      if (!point || (Math.abs(point.x) < 1e-6 && Math.abs(point.y) < 1e-6)) {
        return null;
      }
      return {
        parent: shape.parent,
        anchor,
        rotation: toNumber(entry.object.rotation),
        angle: angleOf(point),
        turned: 0,
      };
    },
  });
}

/**
 * Turn the object by the angle the pointer travels about its anchor, in degrees and
 * rounded to two places. A pointer that does not move leaves the rotation as it is.
 */
function onTurn(event) {
  stepGesture(turn, event, (state, entry) => {
    const point = pointInParent(event, state.rect, state.parent, state.anchor);
    if (!point || (Math.abs(point.x) < 1e-6 && Math.abs(point.y) < 1e-6)) {
      return false;
    }
    const angle = angleOf(point);
    state.turned += wrapDegrees(angle - state.angle);
    state.angle = angle;
    if (!state.moved && Math.abs(state.turned) < 0.05) {
      return false;
    }
    entry.object.rotation = round2(state.rotation + state.turned);
    return true;
  });
}

/** Finish a turn, and say what angle the object now has when it changed. */
function endTurn() {
  endGesture(turn, (entry) => {
    return `Turned ${entry.object.id} to ${entry.object.rotation} degrees. Save stores the change.`;
  });
}

/**
 * Start scaling the selected object from the square set back from its corner.
 *
 * The distance from the anchor is read in the frame the object's own rotation
 * leaves, and divided by the distance the press started at: the press changes
 * nothing, and dragging away from the anchor grows the object along each axis. A
 * scale stays at or above `MIN_SCALE`, so an object never collapses to nothing.
 */
function startScale(shape, event) {
  startGesture(scaling, shape, event, {
    handle: true,
    when: () => shape.box && shape.parent,
    part: (entry, rect) => {
      const anchor = { x: toNumber(entry.object.x), y: toNumber(entry.object.y) };
      const rotation = toNumber(entry.object.rotation);
      const start = pointInOwnAxes(event, rect, shape.parent, anchor, rotation);
      if (!start || (Math.abs(start.x) < 1e-3 && Math.abs(start.y) < 1e-3)) {
        return null;
      }
      return {
        parent: shape.parent,
        anchor,
        rotation,
        scales: [scaleOf(entry.object, "scale_x"), scaleOf(entry.object, "scale_y")],
        start,
      };
    },
  });
}

/**
 * Scale the object by the ratio the pointer's distance from its anchor changed, on
 * each of its own axes. An axis whose first distance is zero keeps its scale, because
 * no ratio can be read from it, and neither scale goes under `MIN_SCALE`.
 */
function onScale(event) {
  stepGesture(scaling, event, (state, entry) => {
    const point = pointInOwnAxes(
      event,
      state.rect,
      state.parent,
      state.anchor,
      state.rotation,
    );
    if (!point) {
      return false;
    }
    const ratioX = Math.abs(state.start.x) < 1e-3 ? 1 : point.x / state.start.x;
    const ratioY = Math.abs(state.start.y) < 1e-3 ? 1 : point.y / state.start.y;
    if (!state.moved && Math.abs(ratioX - 1) < 0.01 && Math.abs(ratioY - 1) < 0.01) {
      return false;
    }
    entry.object.scale_x = round2(Math.max(MIN_SCALE, state.scales[0] * ratioX));
    entry.object.scale_y = round2(Math.max(MIN_SCALE, state.scales[1] * ratioY));
    return true;
  });
}

/** Finish a scale, and say what scales the object now has when it changed. */
function endScale() {
  endGesture(scaling, (entry) => {
    const scales = `scale_x ${entry.object.scale_x}, scale_y ${entry.object.scale_y}`;
    return `Scaled ${entry.object.id} to ${scales}. Save stores the change.`;
  });
}

/**
 * Select the shape a press names, unless the press was the end of a drag: that
 * click only repeats the selection the drag made and would drop its note.
 */
function onFigureClick(shape) {
  if (swallowClick) {
    swallowClick = false;
    return;
  }
  selectPath(shape.path);
}

/**
 * Add an object of the chosen type to the chosen layer or group.
 *
 * RenderSpec requires a `type`, an id no other object in that layer holds
 * (§8.1, §11 rule 6), and each property the type publishes as required
 * (§8.2). The form asks for all of them, so the object joins the document only
 * with values the schema accepts for them; a number outside the bounds the
 * schema states is refused with the reason. A `group` also carries
 * `objects` (§8.2.12), which the form makes empty: the object joins the group
 * by naming the group as its place, so a group is filled one child at a time.
 * The new object is selected, so its properties open beside the outline.
 */
function addObject() {
  const id = addId.value.trim();
  const target = addTargets.value.find((entry) => entry.path === addTarget.value);
  if (!target) {
    addNote.value = "Choose the layer or group the object joins.";
    return;
  }
  if (!id) {
    addNote.value = "Add needs an id for the object.";
    return;
  }
  if (!/^[a-zA-Z0-9_-]+$/.test(id)) {
    addNote.value = "The id may hold letters, digits, - and _ only.";
    return;
  }
  if (
    objectsOf(edited.value).some(
      (entry) => entry.layerId === target.layerId && entry.object.id === id,
    )
  ) {
    addNote.value = `This layer already holds an object with the id ${id}.`;
    return;
  }
  const values = {};
  for (const field of addFields.value) {
    const raw = addValues.value[field.name];
    if (raw === "" || raw === undefined || raw === null) {
      addNote.value = `RenderSpec requires ${field.name} for a ${addType.value} object.`;
      return;
    }
    // A list-valued property is read from the `x,y` pairs the form names, and a
    // shape whose schema names a least number of points is refused below it.
    if (field.kind === "points") {
      const read = readPoints(field, raw, addType.value);
      if (read.note) {
        addNote.value = read.note;
        return;
      }
      values[field.name] = read.points;
      continue;
    }
    if (field.kind === "number") {
      const value = Number(raw);
      if (!Number.isFinite(value)) {
        addNote.value = `Add needs ${field.name} as a number.`;
        return;
      }
      if (field.exclusiveMinimum !== undefined && value <= field.exclusiveMinimum) {
        addNote.value = `RenderSpec requires ${field.name} greater than ${field.exclusiveMinimum} for a ${addType.value} object.`;
        return;
      }
      if (field.minimum !== undefined && value < field.minimum) {
        addNote.value = `RenderSpec requires ${field.name} ${field.minimum} or more for a ${addType.value} object.`;
        return;
      }
      values[field.name] = value;
    } else {
      values[field.name] = raw;
    }
  }
  const object = { id, type: addType.value };
  if (addType.value === "group") {
    // §8.2.12 requires the children of a group; a group the form makes has none
    // yet, and the schema accepts an empty list.
    object.objects = [];
  }
  for (const axis of ["x", "y"]) {
    const raw = axis === "x" ? addX.value : addY.value;
    if (raw !== "" && Number.isFinite(Number(raw))) {
      object[axis] = Number(raw);
    }
  }
  Object.assign(object, values);
  const holder = target.holder;
  holder.objects = holder.objects ?? [];
  holder.objects.push(object);
  problem.value = null;
  checked.value = null;
  saved.value = null;
  created.value = null;
  requiredNote.value = null;
  editNote.value = null;
  addNote.value = null;
  addId.value = "";
  discardPreview();
  dirty.value = true;
  selectedLayer.value = null;
  selected.value = {
    layerId: target.layerId,
    path: `${target.path}.objects[${holder.objects.length - 1}]`,
    object,
  };
  resetAddFields();
}

/**
 * Mark the document unsaved after a change to its page or its stock, and say what
 * changed.
 *
 * The canvas draws the page or the label the document now states, so the preview
 * page, which rendered the earlier one, goes as it goes after any other edit.
 */
function sheetChanged(note) {
  forgetAnswers();
  dirty.value = true;
  sheetNote.value = note;
}

/**
 * Write one value of the sheet form into the page or the stock it belongs to.
 *
 * The schema bounds every number this form states — §5.1 a page above zero, and
 * §5.2 a label size and a pitch above zero, whole rows and columns of one or more,
 * and margins of zero or more — so a value that breaks its bound is refused and the
 * field keeps the stored one. The canvas draws the page or the label the document
 * now states, so a change here is the plane beside the outline at once.
 */
function setSheetField(holder, field, event) {
  if (!holder) {
    return;
  }
  const read = readSheetField(field, event.target.value);
  if (read.note) {
    event.target.value = String(holder[field.name] ?? "");
    sheetNote.value = read.note;
    return;
  }
  if (holder[field.name] === read.value) {
    return;
  }
  holder[field.name] = read.value;
  const unit = field.unit ? ` ${field.unit}` : "";
  sheetChanged(`Set the ${field.say} to ${read.value}${unit}. Save stores the change.`);
}

/**
 * Give the document a stock of one label per sheet (§5.2).
 *
 * A stock must state all eight properties, so the form makes one from the page: a
 * label the size of the page in its top-left corner, one row and one column, and
 * the pitches the label's size. The renderer then draws the page as it was, and the
 * writer changes the numbers for the sheet they have.
 */
function makeStock() {
  const stock = addStock(edited.value);
  if (!stock) {
    sheetNote.value =
      "RenderSpec requires a page wider and taller than 0 mm, so the editor cannot make a stock from it.";
    return;
  }
  sheetChanged(
    `Added a stock of one label per sheet, ${stock.width} × ${stock.height} mm. Change its rows, columns and pitches for a sheet of labels. Save stores the change.`,
  );
}

/**
 * Remove the stock, so the document renders page-absolute and the objects sit on
 * the page itself (§5.2). The canvas then draws the page rather than one label.
 */
function dropStock() {
  const stock = edited.value?.stock;
  if (!stock) {
    return;
  }
  delete edited.value.stock;
  sheetChanged(
    `Removed the stock of ${stock.width} × ${stock.height} mm labels, so the objects sit on the page itself. Save stores the change.`,
  );
}

/**
 * Read the stored stocks (API §8.4), every page of them, so the field offers the
 * whole catalog rather than its first page.
 *
 * §6.1 bounds a page at 100 items, and the answer's own `total_pages` ends the walk,
 * so the requests a read makes are the catalog's own pages and no more.
 */
async function readStocks() {
  readingStocks.value = true;
  sheetNote.value = null;
  try {
    const found = [];
    let page = 1;
    let pages = 1;
    do {
      const answer = await request("/stocks", { query: { page, page_size: 100 } });
      found.push(...answer.data);
      pages = answer.pagination?.total_pages ?? 1;
      page += 1;
    } while (page <= pages);
    storedStocks.value = found;
    sheetNote.value = found.length
      ? `Read the ${found.length} stored ${found.length === 1 ? "stock" : "stocks"}. Choose one to put its grid in the document.`
      : "The server stores no stock.";
  } catch (error) {
    sheetNote.value = error.message;
  } finally {
    readingStocks.value = false;
  }
}

/**
 * Put the grid of one stored stock into the document on screen (API §9.2.1), or
 * keep it until a document is open to put it in.
 *
 * The stocks screen links `/editor?stock=<id>`, so a writer reaches the editor with
 * that stock already chosen; nothing is stored, and the grid goes in as soon as a
 * template opens. A stock the translation cannot fill leaves the document as it
 * was, with the reason on screen.
 */
function putStock(stock) {
  if (!edited.value) {
    pendingStock.value = stock;
    return;
  }
  const applied = applyStock(edited.value, stock.document);
  if (applied.note) {
    sheetNote.value = applied.note;
    return;
  }
  pendingStock.value = null;
  const name = stock.document?.metadata?.name ?? stock.id;
  sheetChanged(
    `Put the grid of ${name} into the document: ${applied.stock.rows} × ${applied.stock.columns} labels of ${applied.stock.width} × ${applied.stock.height} mm on a ${applied.page.width} × ${applied.page.height} mm page. Save stores the change.`,
  );
}

/**
 * Put the stored stock the writer chose into the document on screen.
 *
 * The field goes back to its empty choice at once, so the next stock is chosen the
 * same way.
 */
function useStock(event) {
  const chosen = storedStocks.value.find((stock) => stock.id === event.target.value);
  event.target.value = "";
  if (chosen) {
    putStock(chosen);
  }
}

/**
 * Write a property the panel changed, or remove it when the field was cleared,
 * so an optional property stays absent rather than becoming an empty string.
 *
 * The document is no longer the one the server answered about, so every answer
 * on screen is cleared: a stale "accepts this document" or a stale rejection
 * would describe a document that is no longer on screen.
 *
 * A property the schema requires of this type is not deleted when its field is
 * cleared, because RenderSpec would reject the document. A number outside the
 * bounds the schema states (§8.1, §8.2) is refused the same way: the field keeps
 * the stored value and the panel says why, so a change cannot make a document the
 * server must reject.
 */
function change(field, event) {
  problem.value = null;
  checked.value = null;
  saved.value = null;
  created.value = null;
  requiredNote.value = null;
  editNote.value = null;
  transformNote.value = null;
  const object = selected.value.object;
  if (field.kind === "boolean") {
    if (event.target.checked) {
      object[field.name] = true;
    } else {
      delete object[field.name];
    }
    discardPreview();
    dirty.value = true;
    return;
  }
  const raw = event.target.value;
  if (raw === "") {
    if (field.required) {
      if (field.kind === "points") {
        pointsDraft.value = pointsText(object[field.name]);
      } else {
        event.target.value = object[field.name] ?? "";
      }
      requiredNote.value = `RenderSpec requires ${field.name} for a ${object.type} object, so the editor keeps its value.`;
      return;
    }
    delete object[field.name];
  } else if (field.kind === "number") {
    const read = readFieldNumber(field, raw);
    if (read.note) {
      // The field shows the stored number again, so the panel never shows a value
      // the document does not hold.
      event.target.value = object[field.name] ?? "";
      editNote.value = read.note;
      return;
    }
    object[field.name] = read.value;
  } else if (field.kind === "points") {
    // The schema names the least number of points each shape needs (§8.2.6,
    // §8.2.7), so text that gives fewer, or no number pair at all, leaves the
    // stored list as it was. The field keeps the text the writer typed, so the
    // list can be typed one character at a time until the text is valid.
    pointsDraft.value = raw;
    const read = readPoints(field, raw, object.type);
    if (read.note) {
      editNote.value = `${read.note} The object keeps its stored points.`;
      return;
    }
    object[field.name] = read.points;
    pointsDraft.value = pointsText(read.points);
  } else {
    object[field.name] = raw;
  }
  discardPreview();
  dirty.value = true;
}

/**
 * Ask the server to validate the document without storing it (API §8.3), so a
 * rejected edit names its fields before Save.
 */
async function validate() {
  busy.value = true;
  problem.value = null;
  checked.value = null;
  saved.value = null;
  created.value = null;
  requiredNote.value = null;
  editNote.value = null;
  try {
    checked.value = await request(`/templates/${encodeURIComponent(edited.value.id)}/validate`, {
      method: "POST",
      body: edited.value,
    });
  } catch (error) {
    problem.value = error;
  } finally {
    busy.value = false;
  }
}

/**
 * Replace the stored document with the one on screen (API §8.3). The answer is
 * the template resource the server now holds, so the screen shows what it stored
 * rather than the document it sent.
 */
async function save() {
  busy.value = true;
  problem.value = null;
  checked.value = null;
  saved.value = null;
  created.value = null;
  requiredNote.value = null;
  editNote.value = null;
  discardPreview();
  try {
    const template = await request(`/templates/${encodeURIComponent(edited.value.id)}`, {
      method: "PUT",
      body: edited.value,
    });
    edited.value = template.document ?? template;
    saved.value = template;
    selected.value = null;
    selectedLayer.value = null;
    dirty.value = false;
    resetHistory();
    removeDraft(edited.value.id ?? templateId.value);
  } catch (error) {
    problem.value = error;
  } finally {
    busy.value = false;
  }
}

/**
 * Store a copy of the document on screen as a new template (API §8.3).
 *
 * The create operation is how a document joins the catalog, and it validates the
 * body before storing it. The copy takes the id and name the form names and drops
 * the metadata timestamps, which describe the template it was copied from rather
 * than the new one. The answer is the stored template, so the screen holds what
 * the server stored and goes on editing it under its new id. The page beside the
 * form rendered the document this copy replaces, so it goes with the answer.
 */
async function create() {
  const id = newId.value.trim();
  if (!id) {
    return;
  }
  creating.value = true;
  problem.value = null;
  checked.value = null;
  saved.value = null;
  created.value = null;
  requiredNote.value = null;
  editNote.value = null;
  discardPreview();
  const previousId = edited.value.id ?? templateId.value;
  try {
    const { created_at, updated_at, ...document } = edited.value;
    const template = await request("/templates", {
      method: "POST",
      body: { ...document, id, name: newName.value.trim() || document.name },
    });
    edited.value = template.document ?? template;
    templateId.value = edited.value.id ?? id;
    selected.value = null;
    selectedLayer.value = null;
    dirty.value = false;
    resetHistory();
    removeDraft(previousId);
    removeDraft(templateId.value);
    created.value = template;
    newId.value = "";
    newName.value = `${edited.value.name ?? id} copy`;
  } catch (error) {
    problem.value = error;
  } finally {
    creating.value = false;
  }
}

/** Clear the waiting the preview started, and let its loop see the cancellation. */
function stopWaiting() {
  if (timer) {
    clearTimeout(timer);
    timer = null;
  }
  if (wake) {
    const resume = wake;
    wake = null;
    resume();
  }
}

/** Release the page the screen showed, so the browser can drop the file. */
function releasePreview() {
  if (previewUrl.value) {
    URL.revokeObjectURL(previewUrl.value);
    previewUrl.value = null;
  }
  previewName.value = null;
}

/**
 * Drop the page and any answer still on its way from the server.
 *
 * The page showed the document the submission carried. Once that document is
 * replaced — by an edit, a save or another template — the page describes a
 * document that is no longer on screen, so it goes with the answer. A live render
 * still waiting for the typing to pause goes too, because the next change starts
 * the wait again.
 */
function discardPreview() {
  cancelLive();
  run += 1;
  stopWaiting();
  releasePreview();
  previewJob.value = null;
  previewing.value = false;
  previewProblem.value = null;
}

/** Stop a live render that is still waiting for the typing to pause. */
function cancelLive() {
  if (liveTimer) {
    clearTimeout(liveTimer);
    liveTimer = null;
  }
}

/**
 * Render the document on screen once the writer pauses, when Live preview is on.
 *
 * Each change starts the wait again, so a run of keystrokes makes one render job.
 * The wait is dropped when live preview turns off, when the screen is left and
 * when the manual Preview button starts a render.
 */
function scheduleLive() {
  cancelLive();
  if (!live.value || !edited.value) {
    return;
  }
  liveTimer = setTimeout(() => {
    liveTimer = null;
    if (live.value) {
      preview();
    }
  }, LIVE_DELAY_MS);
}

// A change to the document on screen starts the live preview wait again. The deep
// watcher sees the document that open, save, create and every edit write, so each
// edit path does not call it.
watch(edited, scheduleLive, { deep: true });

// Choosing another data row changes the page the preview shows, so the page and
// any render still on its way go, and a live render starts again after the wait.
watch(previewRow, () => {
  discardPreview();
  scheduleLive();
});

// Turning live preview on renders the document after the pause; turning it off
// drops a render that is still waiting.
watch(live, (on) => {
  if (on) {
    scheduleLive();
  } else {
    cancelLive();
  }
});

// Every change to the document on screen joins the local undo history. A gesture
// on the canvas holds its snapshot until it ends, so a drag, resize, turn or scale
// is one step.
watch(edited, recordHistory, { deep: true });

// Keep one draft of the open template in the browser while it holds unsaved
// changes, so a reload, crash or closed tab can offer the edits back. A document
// that matches the stored one again — after undo, save or create — clears the
// draft. The draft offered on open is not cleared while the writer decides.
watch(
  edited,
  () => {
    if (!edited.value) {
      return;
    }
    if (dirty.value) {
      draftOffer.value = null;
      if (writeDraft(edited.value.id ?? templateId.value, edited.value)) {
        draftProblem.value = null;
      } else if (!draftProblem.value) {
        draftProblem.value =
          "This browser could not store a draft of the template. Save stores the document on the server.";
      }
    } else if (!draftOffer.value) {
      removeDraft(edited.value.id ?? templateId.value);
      draftProblem.value = null;
    }
  },
  { deep: true },
);

/**
 * Forget the local history, because the screen now holds a stored document: one
 * it just opened, started blank, saved or created. The document on screen is its
 * own baseline, so undoing back to it is not a change the server has not seen.
 */
function resetHistory() {
  undoStack.value = [];
  redoStack.value = [];
  previewRow.value = "";
  sheetView.value = false;
  documentNote.value = null;
  draftNote.value = null;
  draftProblem.value = null;
  historyDoc = edited.value ? JSON.stringify(edited.value) : null;
  savedDoc = historyDoc;
  gestureBase = null;
}

/** Add one change to the undo history and drop the redo entries a new edit replaces. */
function pushHistory(previous, current) {
  if (previous === null || current === previous) {
    return;
  }
  undoStack.value = [...undoStack.value, previous].slice(-HISTORY_LIMIT);
  redoStack.value = [];
  historyDoc = current;
}

/** Record one change to the document on screen as an undo step. */
function recordHistory(document) {
  if (!document || gestureBase !== null) {
    return;
  }
  const current = JSON.stringify(document);
  if (historyDoc === null) {
    historyDoc = current;
    return;
  }
  pushHistory(historyDoc, current);
}

/**
 * Put one snapshot back on the screen for undo or redo.
 *
 * The restored document can hold other objects, layers, groups and assets, so no
 * object stays selected and the Add form starts as it does when a template opens.
 * Every answer on screen and the page beside the form describe the document the
 * screen just replaced, so both go. The document is dirty unless it matches the one
 * the server holds.
 */
function applyHistory(serialized) {
  historyDoc = serialized;
  edited.value = JSON.parse(serialized);
  selected.value = null;
  selectedLayer.value = null;
  previewRow.value = "";
  pointsDraft.value = "";
  const layers = edited.value.layers ?? [];
  addTarget.value = layers.length ? `layers[${layers.length - 1}]` : "";
  if (!addTypes.value.includes(addType.value)) {
    addType.value = addTypes.value[0];
  }
  resetAddFields();
  forgetAnswers();
  dirty.value = serialized !== savedDoc;
}

/** Put the document before the last change back on screen. */
function undo() {
  if (!undoStack.value.length) {
    return;
  }
  const previous = undoStack.value[undoStack.value.length - 1];
  const current = historyDoc;
  undoStack.value = undoStack.value.slice(0, -1);
  redoStack.value = [...redoStack.value, current];
  applyHistory(previous);
  historyNote.value =
    "Undid the last change. Redo brings it back, and Save stores the restored document.";
}

/** Put back the change the last undo took away. */
function redo() {
  if (!redoStack.value.length) {
    return;
  }
  const next = redoStack.value[redoStack.value.length - 1];
  const current = historyDoc;
  redoStack.value = redoStack.value.slice(0, -1);
  undoStack.value = [...undoStack.value, current].slice(-HISTORY_LIMIT);
  applyHistory(next);
  historyNote.value = "Redid the change. Save stores the restored document.";
}

/** Wait one poll interval, or wake early when the screen stops waiting. */
function pause() {
  return new Promise((resolve) => {
    wake = resolve;
    timer = setTimeout(() => {
      timer = null;
      wake = null;
      resolve();
    }, POLL_MS);
  });
}

/** The §5.5 error a job that ended carries, in the server's own words. */
function failure(job) {
  const error = job.error;
  if (!error) {
    return `The job ended ${job.status}.`;
  }
  return [`The job ended ${job.status}:`, error.message, error.detail]
    .filter(Boolean)
    .join(" ");
}

/** The address a completed job's file is served from (API Spec §8.7). */
function outputPath(job) {
  return job.output_url ?? `/render-jobs/${job.id}/output`;
}

/** Ask for the file the completed job rendered and show it. */
async function showPage(mine) {
  const { blob, type } = await requestFile(outputPath(previewJob.value));
  if (mine !== run) {
    return;
  }
  if (type !== "application/pdf") {
    previewProblem.value = new Error(
      `The server answered ${type}, which this screen cannot show.`,
    );
    return;
  }
  previewName.value = `${previewJob.value.id}.pdf`;
  previewUrl.value = URL.createObjectURL(blob);
}

/**
 * Follow the job the submission answered until it finishes, one read per poll
 * interval, then show the page it rendered.
 */
async function followPage(mine) {
  for (let attempt = 0; attempt <= POLL_LIMIT; attempt += 1) {
    if (mine !== run) {
      return;
    }
    const status = previewJob.value.status;
    if (status === "completed") {
      await showPage(mine);
      return;
    }
    if (status === "failed" || status === "cancelled") {
      if (mine === run) {
        previewProblem.value = new Error(failure(previewJob.value));
      }
      return;
    }
    if (attempt === POLL_LIMIT) {
      previewProblem.value = new Error(
        `The job is still ${status} after a minute. The Jobs screen shows it.`,
      );
      return;
    }
    await pause();
    if (mine !== run) {
      return;
    }
    const next = await request(`/render-jobs/${previewJob.value.id}`);
    // A change or a newer render while this read was on its way makes the answer
    // stale: it must not replace the job on screen.
    if (mine !== run) {
      return;
    }
    previewJob.value = next;
  }
}

/**
 * The render job body the Preview button and the live preview submit: the
 * document on screen, and, when the writer chose one data row, that row as the
 * job's `data`.
 *
 * API §9.2.2 rule 3 sets the effective document's `data` to the job's payload
 * when the job names one, in place of the document's rows. So the page shows the
 * chosen row alone: in stock-grid mode it fills the first label and the other
 * labels stay empty (§10.2).
 */
function previewBody() {
  const rows = dataRowsOf(edited.value);
  const at = previewRow.value === "" ? -1 : Number(previewRow.value);
  const body = { document: edited.value, output: { format: "pdf" } };
  if (Number.isInteger(at) && at >= 0 && at < rows.length) {
    body.data = [rows[at]];
  }
  return body;
}

/**
 * Submit the document on screen as a render job and show the page beside it.
 *
 * API §8.7 accepts a `document` instead of a `template_id`, so the page is the
 * edit as it stands rather than what the server last stored. Nothing is stored:
 * the job renders it and the file is released when the page is replaced.
 */
async function preview() {
  discardPreview();
  const mine = run;
  previewing.value = true;
  try {
    const started = await request("/render-jobs", {
      method: "POST",
      body: previewBody(),
    });
    // A change or a newer render while the submission was on its way makes this
    // job stale, so the screen forgets it and follows nothing.
    if (mine !== run) {
      return;
    }
    previewJob.value = started;
    await followPage(mine);
  } catch (error) {
    if (mine === run) {
      previewProblem.value = error;
    }
  } finally {
    if (mine === run) {
      previewing.value = false;
    }
  }
}

onBeforeUnmount(() => {
  window.removeEventListener("beforeunload", warnBeforeUnload);
  discardPreview();
});
</script>

<style scoped>
.editor__open {
  display: flex;
  flex-wrap: wrap;
  gap: 1rem;
  align-items: flex-end;
  margin: 1.5rem 0;
}

.editor__field {
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
  margin-bottom: 0.5rem;
}

.editor__problem {
  border-left: 3px solid #a33;
  padding-left: 0.75rem;
}

.editor__blank {
  display: flex;
  flex-wrap: wrap;
  gap: 1rem;
  align-items: flex-end;
  margin: 1.5rem 0;
}

.editor__blank-title,
.editor__blank-hint {
  flex-basis: 100%;
  margin: 0;
}

.editor__blank-hint {
  color: #45453f;
}

.editor__blank-note {
  flex-basis: 100%;
  margin: 0;
}

.editor__unsaved {
  border: 1px solid #a33;
  padding: 0.75rem;
  margin: 1rem 0;
}

.editor__draft {
  border: 1px solid #8a5a00;
  padding: 0.75rem;
  margin: 1rem 0;
}

.editor__draft p {
  margin: 0 0 0.5rem;
}

.editor__draft-note {
  color: #45453f;
}

.editor__summary {
  color: #45453f;
}

.editor__body {
  display: flex;
  flex-wrap: wrap;
  gap: 2rem;
  align-items: flex-start;
}

.editor__outline {
  flex: 1 1 18rem;
}

.editor__panel {
  flex: 1 1 22rem;
}

.editor__canvas {
  flex: 1 1 26rem;
}

.editor__page,
.editor__sheet-view {
  display: block;
  width: 100%;
  height: auto;
  border: 1px solid #999;
  background: #f4f4f4;
}

.editor__sheet-view-toggle {
  display: inline-flex;
  gap: 0.35rem;
  align-items: center;
  margin-bottom: 0.5rem;
}

.editor__label-box {
  fill: #ffffff;
  stroke: #888888;
  stroke-width: 0.2;
  stroke-dasharray: 1 0.6;
}

.editor__label-frame--outside .editor__label-box {
  stroke: #b3261e;
}

.editor__sheet {
  fill: #ffffff;
  stroke: #bbbbbb;
  stroke-width: 0.2;
}

.editor__figure {
  cursor: grab;
}

.editor__figure--dragging {
  cursor: grabbing;
}

.editor__figure--readonly {
  cursor: default;
}

.editor__figure--selected {
  filter: drop-shadow(0 0 1px #b3261e) drop-shadow(0 0 1px #b3261e);
}

.editor__figure--empty {
  stroke: #7a7a7a;
  stroke-width: 0.3;
  stroke-dasharray: 1 1;
}

.editor__selection {
  fill: none;
  stroke: #b3261e;
  stroke-width: 1;
  stroke-dasharray: 2 2;
  pointer-events: none;
}

.editor__resize {
  fill: #b3261e;
  stroke: #ffffff;
  stroke-width: 1;
  stroke-dasharray: none;
  cursor: nwse-resize;
}

.editor__scale {
  fill: #ffffff;
  stroke: #b3261e;
  stroke-width: 1;
  stroke-dasharray: none;
  cursor: nwse-resize;
}

.editor__turn {
  fill: #b3261e;
  stroke: #ffffff;
  stroke-width: 1;
  stroke-dasharray: none;
  cursor: grab;
}

.editor__canvas-note {
  margin: 0.35rem 0 0;
  font-size: 0.9rem;
  color: #555;
}

.editor__canvas-note--outside {
  color: #a33;
}

.editor__preview {
  flex: 1 1 24rem;
}

.editor__preview-status,
.editor__preview-hint {
  color: #5b5b54;
}

.editor__frame {
  width: 100%;
  height: 30rem;
  border: 1px solid #d8d8d3;
  background: #fff;
}

.editor__layers,
.editor__objects {
  list-style: none;
  margin: 0;
  padding: 0;
}

.editor__layer {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
  align-items: baseline;
  margin: 1rem 0 0.35rem;
  font-weight: 600;
}

.editor__layer--selected {
  border-left: 2px solid currentColor;
  padding-left: 0.4rem;
}

.editor__layer-name {
  display: flex;
  gap: 0.4rem;
  align-items: baseline;
  padding: 0;
  background: none;
  border: none;
  font: inherit;
  cursor: pointer;
}

.editor__layer-id,
.editor__layer-state {
  font-weight: 400;
  font-size: 0.85em;
  color: #5b5b54;
}

.editor__count {
  font-weight: 400;
  color: #5b5b54;
}

.editor__add-layer {
  display: flex;
  flex-wrap: wrap;
  gap: 0.75rem;
  align-items: center;
  margin: 0.5rem 0 1rem;
  color: #5b5b54;
}

.editor__add-layer button {
  flex-basis: auto;
}

.editor__layer-hint {
  color: #5b5b54;
}

.editor__layer-note {
  border-left: 3px solid #8a5a00;
  padding-left: 0.75rem;
}

.editor__object {
  display: flex;
  gap: 0.5rem;
  align-items: baseline;
  width: 100%;
  text-align: left;
  padding: 0.25rem 0.5rem;
  background: none;
  border: 1px solid transparent;
  border-radius: 3px;
  cursor: pointer;
}

.editor__object--selected {
  border-color: currentColor;
}

.editor__type {
  font-size: 0.85em;
  color: #5b5b54;
}

.editor__value {
  font-size: 0.85em;
  color: #5b5b54;
  margin-left: auto;
  text-align: right;
}

.editor__subject {
  margin-top: 0;
}

.editor__properties {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(9rem, 1fr));
  gap: 0.5rem 1rem;
}

.editor__actions {
  display: flex;
  gap: 1rem;
  align-items: center;
  margin: 1.5rem 0 1rem;
}

.editor__live {
  display: flex;
  gap: 0.35rem;
  align-items: center;
}

.editor__dirty {
  color: #8a5a00;
}

.editor__history {
  color: #5b5b54;
  margin: -0.5rem 0 1rem;
}

.editor__required {
  color: #8a5a00;
}

.editor__checked,
.editor__saved {
  border-left: 3px solid #2f7a3f;
  padding-left: 0.75rem;
}

.editor__note {
  color: #5b5b54;
}

.editor__create {
  display: flex;
  flex-wrap: wrap;
  gap: 1rem;
  align-items: flex-end;
  margin: 1.5rem 0;
  padding-top: 1rem;
  border-top: 1px solid #d8d8d3;
}

.editor__create h3 {
  flex-basis: 100%;
  margin: 0;
  font-size: 1rem;
}

.editor__add {
  display: flex;
  flex-wrap: wrap;
  gap: 1rem;
  align-items: flex-end;
  margin: 1.5rem 0 1rem;
  padding-top: 1rem;
  border-top: 1px solid #d8d8d3;
}

.editor__add h3 {
  flex-basis: 100%;
  margin: 0;
  font-size: 1rem;
}

.editor__add-hint {
  flex-basis: 100%;
  margin: 0;
  color: #5b5b54;
}

.editor__add-note {
  flex-basis: 100%;
  margin: 0;
  color: #a33;
}

.editor__order {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
  margin-bottom: 0.75rem;
}

.editor__edit-note {
  border-left: 3px solid #8a5a00;
  padding-left: 0.75rem;
}

.editor__create-hint {
  flex-basis: 100%;
  margin: 0;
  color: #5b5b54;
}

.editor__move-hint {
  margin: -0.25rem 0 0.75rem;
  color: #5b5b54;
}

.editor__transforms {
  margin-top: 1rem;
  padding-top: 1rem;
  border-top: 1px solid #d8d8d3;
}

.editor__transforms h4 {
  margin: 0 0 0.35rem;
  font-size: 0.95rem;
}

.editor__transform-hint {
  margin: 0 0 0.5rem;
  color: #5b5b54;
}

.editor__transform-list {
  margin: 0 0 0.75rem;
  padding-left: 1.25rem;
}

.editor__transform-list li {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
  align-items: baseline;
  margin-bottom: 0.25rem;
}

.editor__transform-add {
  display: flex;
  flex-wrap: wrap;
  gap: 1rem;
  align-items: flex-end;
}

.editor__transform-note {
  flex-basis: 100%;
  margin: 0;
  color: #a33;
}

.editor__sheet {
  display: flex;
  flex-wrap: wrap;
  gap: 1rem;
  align-items: flex-end;
  margin: 1rem 0;
  padding-top: 1rem;
  border-top: 1px solid #d8d8d3;
}

.editor__sheet h3 {
  flex-basis: 100%;
  margin: 0;
  font-size: 1rem;
}

.editor__sheet-hint {
  flex-basis: 100%;
  margin: 0;
  color: #5b5b54;
}

.editor__sheet-note {
  flex-basis: 100%;
  margin: 0;
  color: #a33;
}

.editor__pending-stock {
  border-left: 3px solid #8a5a00;
  padding-left: 0.75rem;
}

.editor__stored-stock {
  display: flex;
  flex-wrap: wrap;
  gap: 1rem;
  align-items: flex-end;
  flex-basis: 100%;
  padding-top: 1rem;
  border-top: 1px solid #d8d8d3;
}

.editor__assets {
  margin: 1rem 0;
  padding-top: 1rem;
  border-top: 1px solid #d8d8d3;
}

.editor__assets h3 {
  margin: 0 0 0.35rem;
  font-size: 1rem;
}

.editor__assets-hint {
  margin: 0 0 0.5rem;
  color: #5b5b54;
}

.editor__asset-list {
  list-style: none;
  margin: 0 0 0.75rem;
  padding: 0;
}

.editor__asset {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
  align-items: baseline;
  margin-bottom: 0.35rem;
}

.editor__asset-type {
  font-size: 0.85em;
  color: #5b5b54;
}

.editor__asset-source {
  font-size: 0.85em;
  color: #5b5b54;
  overflow-wrap: anywhere;
}

.editor__asset-add,
.editor__asset-upload {
  display: flex;
  flex-wrap: wrap;
  gap: 1rem;
  align-items: flex-end;
  margin-top: 0.75rem;
}

.editor__asset-note {
  margin: 0.75rem 0 0;
  border-left: 3px solid #8a5a00;
  padding-left: 0.75rem;
}

.editor__document {
  display: flex;
  flex-wrap: wrap;
  gap: 1rem;
  align-items: flex-end;
  margin: 1rem 0;
  padding-top: 1rem;
  border-top: 1px solid #d8d8d3;
}

.editor__document h3,
.editor__document-hint,
.editor__document-note {
  flex-basis: 100%;
  margin: 0;
}

.editor__document h3 {
  font-size: 1rem;
}

.editor__document-hint {
  color: #5b5b54;
}

.editor__document-note {
  border-left: 3px solid #8a5a00;
  padding-left: 0.75rem;
}

.editor__data {
  margin: 1rem 0;
  padding-top: 1rem;
  border-top: 1px solid #d8d8d3;
}

.editor__data h3 {
  margin: 0 0 0.35rem;
  font-size: 1rem;
}

.editor__data-hint {
  margin: 0 0 0.5rem;
  color: #5b5b54;
}

.editor__data-rows {
  list-style: none;
  margin: 0 0 0.75rem;
  padding: 0;
}

.editor__data-row {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
  align-items: baseline;
  margin-bottom: 0.35rem;
}

.editor__data-values {
  font-size: 0.85em;
  color: #5b5b54;
  overflow-wrap: anywhere;
}

.editor__data-add,
.editor__data-csv {
  display: flex;
  flex-wrap: wrap;
  gap: 1rem;
  align-items: flex-end;
  margin-top: 0.75rem;
}

.editor__data-note {
  margin: 0.75rem 0 0;
  border-left: 3px solid #8a5a00;
  padding-left: 0.75rem;
}
</style>
