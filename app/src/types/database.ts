
export type Json = string | number | boolean | null | { [key: string]: Json | undefined } | Json[]

export type Database = {
  
  "public": {
          Tables: {
            "account_subject_hashes": {
                  Row: {
                    "first_seen_at": string,"hmac_key_id": string,"last_seen_at": string | null,"subject_hash": string,"user_id": string
                  }
                  ComputedFields: never
                  Insert: {
                    "first_seen_at": string,"hmac_key_id": string,"last_seen_at"?: string | null,"subject_hash": string,"user_id": string
                  }
                  Update: {
                    "first_seen_at"?: string,"hmac_key_id"?: string,"last_seen_at"?: string | null,"subject_hash"?: string,"user_id"?: string
                  }
                  Relationships: [
                    {
      foreignKeyName: "account_subject_hashes_user_id_fkey"
      columns: ["user_id"]
isOneToOne: false
      referencedRelation: "profiles"
      referencedColumns: ["id"]
    }
                  ]
                },"consent_audit": {
                  Row: {
                    "account_deleted_at": string | null,"age_confirmed": boolean,"created_at": string,"granted_at": string,"hmac_key_id": string,"id": string,"notice_version": string,"subject_hash": string,"withdrawn_at": string | null
                  }
                  ComputedFields: never
                  Insert: {
                    "account_deleted_at"?: string | null,"age_confirmed": boolean,"created_at"?: string,"granted_at": string,"hmac_key_id": string,"id"?: string,"notice_version": string,"subject_hash": string,"withdrawn_at"?: string | null
                  }
                  Update: {
                    "account_deleted_at"?: string | null,"age_confirmed"?: boolean,"created_at"?: string,"granted_at"?: string,"hmac_key_id"?: string,"id"?: string,"notice_version"?: string,"subject_hash"?: string,"withdrawn_at"?: string | null
                  }
                  Relationships: [
                    
                  ]
                },"consent_events": {
                  Row: {
                    "action": Database["public"]['Enums']["consent_action"],"age_confirmed": boolean,"at": string,"created_at": string,"id": string,"notice_sha256": string,"notice_version": string,"purpose": Database["public"]['Enums']["consent_purpose"],"user_id": string
                  }
                  ComputedFields: never
                  Insert: {
                    "action": Database["public"]['Enums']["consent_action"],"age_confirmed": boolean,"at"?: string,"created_at"?: string,"id"?: string,"notice_sha256": string,"notice_version": string,"purpose": Database["public"]['Enums']["consent_purpose"],"user_id": string
                  }
                  Update: {
                    "action"?: Database["public"]['Enums']["consent_action"],"age_confirmed"?: boolean,"at"?: string,"created_at"?: string,"id"?: string,"notice_sha256"?: string,"notice_version"?: string,"purpose"?: Database["public"]['Enums']["consent_purpose"],"user_id"?: string
                  }
                  Relationships: [
                    
                  ]
                },"events": {
                  Row: {
                    "at": string,"created_at": string,"id": string,"name": string,"props": NonNullable<Json>,"user_id": string
                  }
                  ComputedFields: never
                  Insert: {
                    "at"?: string,"created_at"?: string,"id"?: string,"name": string,"props"?: NonNullable<Json>,"user_id": string
                  }
                  Update: {
                    "at"?: string,"created_at"?: string,"id"?: string,"name"?: string,"props"?: NonNullable<Json>,"user_id"?: string
                  }
                  Relationships: [
                    
                  ]
                },"inbound_addresses": {
                  Row: {
                    "confirm_until": string | null,"confirm_url": string | null,"created_at": string,"last_order_at": string | null,"user_id": string,"word_hash": string
                  }
                  ComputedFields: never
                  Insert: {
                    "confirm_until"?: string | null,"confirm_url"?: string | null,"created_at"?: string,"last_order_at"?: string | null,"user_id": string,"word_hash": string
                  }
                  Update: {
                    "confirm_until"?: string | null,"confirm_url"?: string | null,"created_at"?: string,"last_order_at"?: string | null,"user_id"?: string,"word_hash"?: string
                  }
                  Relationships: [
                    {
      foreignKeyName: "inbound_addresses_user_id_fkey"
      columns: ["user_id"]
isOneToOne: true
      referencedRelation: "profiles"
      referencedColumns: ["id"]
    }
                  ]
                },"invoice_snapshots": {
                  Row: {
                    "ciphertext": string,"created_at": string,"invoice_id": string,"schema_version": number,"user_id": string
                  }
                  ComputedFields: never
                  Insert: {
                    "ciphertext": string,"created_at"?: string,"invoice_id": string,"schema_version": number,"user_id": string
                  }
                  Update: {
                    "ciphertext"?: string,"created_at"?: string,"invoice_id"?: string,"schema_version"?: number,"user_id"?: string
                  }
                  Relationships: [
                    {
      foreignKeyName: "invoice_snapshots_invoice_fk"
      columns: ["invoice_id","user_id"]
isOneToOne: false
      referencedRelation: "invoices"
      referencedColumns: ["id","user_id"]
    }
                  ]
                },"invoices": {
                  Row: {
                    "brand": Database["public"]['Enums']["order_brand"] | null,"confidence": number | null,"created_at": string,"doc_kind": Database["public"]['Enums']["doc_kind"] | null,"error_code": Database["public"]['Enums']["error_code"] | null,"external_order_id": string | null,"file_kind": Database["public"]['Enums']["file_kind"],"id": string,"layout_fingerprint": string | null,"order_id": string | null,"parser_version": string | null,"pdf_deleted_at": string | null,"pdf_expires_at": string | null,"platform": Database["public"]['Enums']["platform"] | null,"review_reasons": (Database["public"]['Enums']["review_reason"])[],"sha256": string,"snapshot_status": Database["public"]['Enums']["snapshot_status"] | null,"status": Database["public"]['Enums']["invoice_status"],"storage_path": string | null,"uploaded_at": string,"user_id": string
                  }
                  ComputedFields: never
                  Insert: {
                    "brand"?: Database["public"]['Enums']["order_brand"] | null,"confidence"?: number | null,"created_at"?: string,"doc_kind"?: Database["public"]['Enums']["doc_kind"] | null,"error_code"?: Database["public"]['Enums']["error_code"] | null,"external_order_id"?: string | null,"file_kind"?: Database["public"]['Enums']["file_kind"],"id"?: string,"layout_fingerprint"?: string | null,"order_id"?: string | null,"parser_version"?: string | null,"pdf_deleted_at"?: string | null,"pdf_expires_at"?: string | null,"platform"?: Database["public"]['Enums']["platform"] | null,"review_reasons"?: (Database["public"]['Enums']["review_reason"])[],"sha256": string,"snapshot_status"?: Database["public"]['Enums']["snapshot_status"] | null,"status"?: Database["public"]['Enums']["invoice_status"],"storage_path"?: string | null,"uploaded_at"?: string,"user_id": string
                  }
                  Update: {
                    "brand"?: Database["public"]['Enums']["order_brand"] | null,"confidence"?: number | null,"created_at"?: string,"doc_kind"?: Database["public"]['Enums']["doc_kind"] | null,"error_code"?: Database["public"]['Enums']["error_code"] | null,"external_order_id"?: string | null,"file_kind"?: Database["public"]['Enums']["file_kind"],"id"?: string,"layout_fingerprint"?: string | null,"order_id"?: string | null,"parser_version"?: string | null,"pdf_deleted_at"?: string | null,"pdf_expires_at"?: string | null,"platform"?: Database["public"]['Enums']["platform"] | null,"review_reasons"?: (Database["public"]['Enums']["review_reason"])[],"sha256"?: string,"snapshot_status"?: Database["public"]['Enums']["snapshot_status"] | null,"status"?: Database["public"]['Enums']["invoice_status"],"storage_path"?: string | null,"uploaded_at"?: string,"user_id"?: string
                  }
                  Relationships: [
                    {
      foreignKeyName: "invoices_order_fk"
      columns: ["order_id","user_id"]
isOneToOne: false
      referencedRelation: "orders"
      referencedColumns: ["id","user_id"]
    }
                  ]
                },"merchant_name_reports": {
                  Row: {
                    "at": string,"created_at": string,"id": string,"merchant_id": string,"name_normalised": string,"user_id": string
                  }
                  ComputedFields: never
                  Insert: {
                    "at"?: string,"created_at"?: string,"id"?: string,"merchant_id": string,"name_normalised": string,"user_id": string
                  }
                  Update: {
                    "at"?: string,"created_at"?: string,"id"?: string,"merchant_id"?: string,"name_normalised"?: string,"user_id"?: string
                  }
                  Relationships: [
                    {
      foreignKeyName: "merchant_name_reports_merchant_id_fkey"
      columns: ["merchant_id"]
isOneToOne: false
      referencedRelation: "merchants"
      referencedColumns: ["id"]
    }
                  ]
                },"merchants": {
                  Row: {
                    "city": string | null,"created_at": string,"fssai": string | null,"gstin": string | null,"id": string,"name_raw": string | null,"platform": Database["public"]['Enums']["platform"],"state": string | null
                  }
                  ComputedFields: never
                  Insert: {
                    "city"?: string | null,"created_at"?: string,"fssai"?: string | null,"gstin"?: string | null,"id"?: string,"name_raw"?: string | null,"platform": Database["public"]['Enums']["platform"],"state"?: string | null
                  }
                  Update: {
                    "city"?: string | null,"created_at"?: string,"fssai"?: string | null,"gstin"?: string | null,"id"?: string,"name_raw"?: string | null,"platform"?: Database["public"]['Enums']["platform"],"state"?: string | null
                  }
                  Relationships: [
                    
                  ]
                },"order_charges": {
                  Row: {
                    "amount": number,"created_at": string,"discount_funder": Database["public"]['Enums']["discount_funder"] | null,"id": string,"kind": Database["public"]['Enums']["charge_kind"],"label_raw": string,"order_id": string,"source_invoice_id": string,"tax_component": Database["public"]['Enums']["tax_component"] | null,"tax_rate_bp": number | null,"taxed_charge_kind": Database["public"]['Enums']["charge_kind"] | null,"user_id": string
                  }
                  ComputedFields: never
                  Insert: {
                    "amount": number,"created_at"?: string,"discount_funder"?: Database["public"]['Enums']["discount_funder"] | null,"id"?: string,"kind": Database["public"]['Enums']["charge_kind"],"label_raw": string,"order_id": string,"source_invoice_id": string,"tax_component"?: Database["public"]['Enums']["tax_component"] | null,"tax_rate_bp"?: number | null,"taxed_charge_kind"?: Database["public"]['Enums']["charge_kind"] | null,"user_id": string
                  }
                  Update: {
                    "amount"?: number,"created_at"?: string,"discount_funder"?: Database["public"]['Enums']["discount_funder"] | null,"id"?: string,"kind"?: Database["public"]['Enums']["charge_kind"],"label_raw"?: string,"order_id"?: string,"source_invoice_id"?: string,"tax_component"?: Database["public"]['Enums']["tax_component"] | null,"tax_rate_bp"?: number | null,"taxed_charge_kind"?: Database["public"]['Enums']["charge_kind"] | null,"user_id"?: string
                  }
                  Relationships: [
                    {
      foreignKeyName: "order_charges_order_fk"
      columns: ["order_id","user_id"]
isOneToOne: false
      referencedRelation: "orders"
      referencedColumns: ["id","user_id"]
    },{
      foreignKeyName: "order_charges_source_invoice_fk"
      columns: ["source_invoice_id","order_id","user_id"]
isOneToOne: false
      referencedRelation: "invoices"
      referencedColumns: ["id","order_id","user_id"]
    }
                  ]
                },"order_corrections": {
                  Row: {
                    "at": string,"created_at": string,"field_path": string,"id": string,"new_value": Json | null,"old_value": Json | null,"order_id": string,"user_id": string
                  }
                  ComputedFields: never
                  Insert: {
                    "at"?: string,"created_at"?: string,"field_path": string,"id"?: string,"new_value"?: Json | null,"old_value"?: Json | null,"order_id": string,"user_id": string
                  }
                  Update: {
                    "at"?: string,"created_at"?: string,"field_path"?: string,"id"?: string,"new_value"?: Json | null,"old_value"?: Json | null,"order_id"?: string,"user_id"?: string
                  }
                  Relationships: [
                    {
      foreignKeyName: "order_corrections_order_fk"
      columns: ["order_id","user_id"]
isOneToOne: false
      referencedRelation: "orders"
      referencedColumns: ["id","user_id"]
    }
                  ]
                },"order_items": {
                  Row: {
                    "created_at": string,"id": string,"is_veg": boolean | null,"line_kind": Database["public"]['Enums']["line_kind"],"line_no": number,"line_total": number,"normalised_item_id": string | null,"order_id": string,"parent_item_id": string | null,"quantity": number,"quantity_unit": string | null,"raw_name": string,"source_invoice_id": string,"unit_price": number,"user_id": string,"variant_raw": string | null
                  }
                  ComputedFields: never
                  Insert: {
                    "created_at"?: string,"id"?: string,"is_veg"?: boolean | null,"line_kind": Database["public"]['Enums']["line_kind"],"line_no": number,"line_total": number,"normalised_item_id"?: string | null,"order_id": string,"parent_item_id"?: string | null,"quantity": number,"quantity_unit"?: string | null,"raw_name": string,"source_invoice_id": string,"unit_price": number,"user_id": string,"variant_raw"?: string | null
                  }
                  Update: {
                    "created_at"?: string,"id"?: string,"is_veg"?: boolean | null,"line_kind"?: Database["public"]['Enums']["line_kind"],"line_no"?: number,"line_total"?: number,"normalised_item_id"?: string | null,"order_id"?: string,"parent_item_id"?: string | null,"quantity"?: number,"quantity_unit"?: string | null,"raw_name"?: string,"source_invoice_id"?: string,"unit_price"?: number,"user_id"?: string,"variant_raw"?: string | null
                  }
                  Relationships: [
                    {
      foreignKeyName: "order_items_order_fk"
      columns: ["order_id","user_id"]
isOneToOne: false
      referencedRelation: "orders"
      referencedColumns: ["id","user_id"]
    },{
      foreignKeyName: "order_items_parent_fk"
      columns: ["parent_item_id","order_id"]
isOneToOne: false
      referencedRelation: "order_items"
      referencedColumns: ["id","order_id"]
    },{
      foreignKeyName: "order_items_source_invoice_fk"
      columns: ["source_invoice_id","order_id","user_id"]
isOneToOne: false
      referencedRelation: "invoices"
      referencedColumns: ["id","order_id","user_id"]
    }
                  ]
                },"orders": {
                  Row: {
                    "brand": Database["public"]['Enums']["order_brand"] | null,"completeness": Database["public"]['Enums']["order_completeness"],"corrected_at": string | null,"created_at": string,"currency": string,"discount_total": number,"external_order_id": string,"fee_total": number,"grand_total": number,"id": string,"item_total": number,"merchant_city": string | null,"merchant_id": string | null,"merchant_name_raw": string | null,"ordered_at": string,"ordered_at_precision": Database["public"]['Enums']["time_precision"],"platform": Database["public"]['Enums']["platform"],"tax_total": number,"user_id": string
                  }
                  ComputedFields: never
                  Insert: {
                    "brand"?: Database["public"]['Enums']["order_brand"] | null,"completeness": Database["public"]['Enums']["order_completeness"],"corrected_at"?: string | null,"created_at"?: string,"currency"?: string,"discount_total": number,"external_order_id": string,"fee_total": number,"grand_total": number,"id"?: string,"item_total": number,"merchant_city"?: string | null,"merchant_id"?: string | null,"merchant_name_raw"?: string | null,"ordered_at": string,"ordered_at_precision": Database["public"]['Enums']["time_precision"],"platform": Database["public"]['Enums']["platform"],"tax_total": number,"user_id": string
                  }
                  Update: {
                    "brand"?: Database["public"]['Enums']["order_brand"] | null,"completeness"?: Database["public"]['Enums']["order_completeness"],"corrected_at"?: string | null,"created_at"?: string,"currency"?: string,"discount_total"?: number,"external_order_id"?: string,"fee_total"?: number,"grand_total"?: number,"id"?: string,"item_total"?: number,"merchant_city"?: string | null,"merchant_id"?: string | null,"merchant_name_raw"?: string | null,"ordered_at"?: string,"ordered_at_precision"?: Database["public"]['Enums']["time_precision"],"platform"?: Database["public"]['Enums']["platform"],"tax_total"?: number,"user_id"?: string
                  }
                  Relationships: [
                    {
      foreignKeyName: "orders_merchant_id_fkey"
      columns: ["merchant_id"]
isOneToOne: false
      referencedRelation: "merchants"
      referencedColumns: ["id"]
    }
                  ]
                },"parse_feedback": {
                  Row: {
                    "created_at": string,"field_path": string | null,"id": string,"invoice_id": string,"note": string | null,"pinned_at": string | null,"resolved_at": string | null,"status": Database["public"]['Enums']["feedback_status"],"user_id": string
                  }
                  ComputedFields: never
                  Insert: {
                    "created_at"?: string,"field_path"?: string | null,"id"?: string,"invoice_id": string,"note"?: string | null,"pinned_at"?: string | null,"resolved_at"?: string | null,"status"?: Database["public"]['Enums']["feedback_status"],"user_id": string
                  }
                  Update: {
                    "created_at"?: string,"field_path"?: string | null,"id"?: string,"invoice_id"?: string,"note"?: string | null,"pinned_at"?: string | null,"resolved_at"?: string | null,"status"?: Database["public"]['Enums']["feedback_status"],"user_id"?: string
                  }
                  Relationships: [
                    {
      foreignKeyName: "parse_feedback_invoice_fk"
      columns: ["invoice_id","user_id"]
isOneToOne: false
      referencedRelation: "invoices"
      referencedColumns: ["id","user_id"]
    }
                  ]
                },"profiles": {
                  Row: {
                    "consent_version": string | null,"consented_at": string | null,"created_at": string,"id": string,"last_active_at": string | null,"tombstoned_at": string | null
                  }
                  ComputedFields: never
                  Insert: {
                    "consent_version"?: string | null,"consented_at"?: string | null,"created_at"?: string,"id": string,"last_active_at"?: string | null,"tombstoned_at"?: string | null
                  }
                  Update: {
                    "consent_version"?: string | null,"consented_at"?: string | null,"created_at"?: string,"id"?: string,"last_active_at"?: string | null,"tombstoned_at"?: string | null
                  }
                  Relationships: [
                    
                  ]
                },"rate_limits": {
                  Row: {
                    "bucket": string,"count": number,"created_at": string,"user_id": string,"window_start": string
                  }
                  ComputedFields: never
                  Insert: {
                    "bucket": string,"count": number,"created_at"?: string,"user_id": string,"window_start": string
                  }
                  Update: {
                    "bucket"?: string,"count"?: number,"created_at"?: string,"user_id"?: string,"window_start"?: string
                  }
                  Relationships: [
                    
                  ]
                },"security_events": {
                  Row: {
                    "at": string,"created_at": string,"details": Json | null,"event": string,"id": string,"request_id": string | null,"subject_hash": string | null
                  }
                  ComputedFields: never
                  Insert: {
                    "at"?: string,"created_at"?: string,"details"?: Json | null,"event": string,"id"?: string,"request_id"?: string | null,"subject_hash"?: string | null
                  }
                  Update: {
                    "at"?: string,"created_at"?: string,"details"?: Json | null,"event"?: string,"id"?: string,"request_id"?: string | null,"subject_hash"?: string | null
                  }
                  Relationships: [
                    
                  ]
                },"user_keys": {
                  Row: {
                    "created_at": string,"dek_id": string,"master_key_id": string,"user_id": string,"wrapped_dek": string
                  }
                  ComputedFields: never
                  Insert: {
                    "created_at"?: string,"dek_id"?: string,"master_key_id": string,"user_id": string,"wrapped_dek": string
                  }
                  Update: {
                    "created_at"?: string,"dek_id"?: string,"master_key_id"?: string,"user_id"?: string,"wrapped_dek"?: string
                  }
                  Relationships: [
                    
                  ]
                }
          }
          Views: {
            [_ in never]: never
          }
          Functions: {
            "account_limit":
{ Args: Record<PropertyKey, never>; Returns: number
                           },
"active_pin_started_at":
{ Args: { "p_invoice_id": string,"p_now": string,"p_user_id": string }; Returns: string
                           },
"feedback_pin_cap":
{ Args: Record<PropertyKey, never>; Returns: string
                           },
"limit_new_accounts":
{ Args: { "event": Json }; Returns: Json
                           },
"pdf_held_until":
{ Args: { "p_invoice_id": string,"p_now": string,"p_user_id": string }; Returns: string
                           },
"purge_consent_audit":
{ Args: { "p_now": string }; Returns: number
                           },
"purge_security_events":
{ Args: { "p_now": string }; Returns: number
                           },
"take_rate_limit":
{ Args: { "p_bucket": string,"p_limit": number,"p_user": string,"p_window": string }; Returns: boolean
                           }
          }
          Enums: {
            "charge_kind": "delivery"|"platform"|"payment_fee"|"packaging"|"small_cart"|"surge"|"tip"|"donation"|"discount"|"tax"|"round_off"|"other"|"quick_mode","consent_action": "granted"|"withdrawn","consent_purpose": "parse_and_show_invoices","discount_funder": "merchant"|"platform"|"unknown","doc_kind": "merchant_tax_invoice"|"platform_fee_invoice"|"combined"|"unknown"|"delivery_fee_invoice"|"fee_invoice"|"order_summary","error_code": "not_supported_invoice"|"unsupported_invoice_type"|"image_pdf_unsupported"|"pdf_unprocessable"|"password_protected_pdf"|"file_too_large"|"too_many_pages","feedback_status": "open"|"resolved","file_kind": "pdf"|"email","invoice_status": "processing"|"parsed"|"needs_review"|"failed","line_kind": "item"|"addon"|"combo_component","order_brand": "toing","order_completeness": "complete"|"merchant_only"|"fees_only","platform": "zomato"|"swiggy","review_reason": "arithmetic_mismatch"|"unknown_charge_label"|"new_fingerprint"|"missing_field"|"conflicting_invoice","snapshot_status": "stored"|"skipped_unverified_redaction"|"skipped_unplaced_line"|"skipped_wrapped_name","tax_component": "cgst"|"sgst"|"igst"|"cess","time_precision": "date"|"minute"
          }
          CompositeTypes: {
            [_ in never]: never
          }
        }
}

type DatabaseWithoutInternals = Omit<Database, '__InternalSupabase'>

type DefaultSchema = DatabaseWithoutInternals[Extract<keyof Database, "public">]

export type Tables<
  DefaultSchemaTableNameOrOptions extends
    | keyof (DefaultSchema["Tables"] & DefaultSchema["Views"])
    | { schema: keyof DatabaseWithoutInternals },
  TableName extends DefaultSchemaTableNameOrOptions extends {
    schema: keyof DatabaseWithoutInternals
  }
    ? keyof (DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Tables"] &
        DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Views"])
    : never = never
> = DefaultSchemaTableNameOrOptions extends { schema: keyof DatabaseWithoutInternals }
  ? (DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Tables"] &
      DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Views"])[TableName] extends {
      Row: infer R
    }
    ? R
    : never
  : DefaultSchemaTableNameOrOptions extends keyof (DefaultSchema["Tables"] & DefaultSchema["Views"])
  ? (DefaultSchema["Tables"] & DefaultSchema["Views"])[DefaultSchemaTableNameOrOptions] extends {
      Row: infer R
    }
    ? R
    : never
  : never

export type TablesInsert<
  DefaultSchemaTableNameOrOptions extends
    | keyof DefaultSchema["Tables"]
    | { schema: keyof DatabaseWithoutInternals },
  TableName extends DefaultSchemaTableNameOrOptions extends {
    schema: keyof DatabaseWithoutInternals
  }
    ? keyof DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Tables"]
    : never = never
> = DefaultSchemaTableNameOrOptions extends { schema: keyof DatabaseWithoutInternals }
  ? DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Tables"][TableName] extends {
      Insert: infer I
    }
    ? I
    : never
  : DefaultSchemaTableNameOrOptions extends keyof DefaultSchema["Tables"]
  ? DefaultSchema["Tables"][DefaultSchemaTableNameOrOptions] extends {
      Insert: infer I
    }
    ? I
    : never
  : never

export type TablesUpdate<
  DefaultSchemaTableNameOrOptions extends
    | keyof DefaultSchema["Tables"]
    | { schema: keyof DatabaseWithoutInternals },
  TableName extends DefaultSchemaTableNameOrOptions extends {
    schema: keyof DatabaseWithoutInternals
  }
    ? keyof DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Tables"]
    : never = never
> = DefaultSchemaTableNameOrOptions extends { schema: keyof DatabaseWithoutInternals }
  ? DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Tables"][TableName] extends {
      Update: infer U
    }
    ? U
    : never
  : DefaultSchemaTableNameOrOptions extends keyof DefaultSchema["Tables"]
  ? DefaultSchema["Tables"][DefaultSchemaTableNameOrOptions] extends {
      Update: infer U
    }
    ? U
    : never
  : never

export type Enums<
  DefaultSchemaEnumNameOrOptions extends
    | keyof DefaultSchema["Enums"]
    | { schema: keyof DatabaseWithoutInternals },
  EnumName extends DefaultSchemaEnumNameOrOptions extends {
    schema: keyof DatabaseWithoutInternals
  }
    ? keyof DatabaseWithoutInternals[DefaultSchemaEnumNameOrOptions["schema"]]["Enums"]
    : never = never
> = DefaultSchemaEnumNameOrOptions extends { schema: keyof DatabaseWithoutInternals }
  ? DatabaseWithoutInternals[DefaultSchemaEnumNameOrOptions["schema"]]["Enums"][EnumName]
  : DefaultSchemaEnumNameOrOptions extends keyof DefaultSchema["Enums"]
  ? DefaultSchema["Enums"][DefaultSchemaEnumNameOrOptions]
  : never

export type CompositeTypes<
  PublicCompositeTypeNameOrOptions extends
    | keyof DefaultSchema["CompositeTypes"]
    | { schema: keyof DatabaseWithoutInternals },
  CompositeTypeName extends PublicCompositeTypeNameOrOptions extends {
    schema: keyof DatabaseWithoutInternals
  }
    ? keyof DatabaseWithoutInternals[PublicCompositeTypeNameOrOptions["schema"]]["CompositeTypes"]
    : never = never
> = PublicCompositeTypeNameOrOptions extends { schema: keyof DatabaseWithoutInternals }
  ? DatabaseWithoutInternals[PublicCompositeTypeNameOrOptions["schema"]]["CompositeTypes"][CompositeTypeName]
  : PublicCompositeTypeNameOrOptions extends keyof DefaultSchema["CompositeTypes"]
  ? DefaultSchema["CompositeTypes"][PublicCompositeTypeNameOrOptions]
  : never

export const Constants = {
  "public": {
          Enums: {
            "charge_kind": ["delivery", "platform", "payment_fee", "packaging", "small_cart", "surge", "tip", "donation", "discount", "tax", "round_off", "other", "quick_mode"],"consent_action": ["granted", "withdrawn"],"consent_purpose": ["parse_and_show_invoices"],"discount_funder": ["merchant", "platform", "unknown"],"doc_kind": ["merchant_tax_invoice", "platform_fee_invoice", "combined", "unknown", "delivery_fee_invoice", "fee_invoice", "order_summary"],"error_code": ["not_supported_invoice", "unsupported_invoice_type", "image_pdf_unsupported", "pdf_unprocessable", "password_protected_pdf", "file_too_large", "too_many_pages"],"feedback_status": ["open", "resolved"],"file_kind": ["pdf", "email"],"invoice_status": ["processing", "parsed", "needs_review", "failed"],"line_kind": ["item", "addon", "combo_component"],"order_brand": ["toing"],"order_completeness": ["complete", "merchant_only", "fees_only"],"platform": ["zomato", "swiggy"],"review_reason": ["arithmetic_mismatch", "unknown_charge_label", "new_fingerprint", "missing_field", "conflicting_invoice"],"snapshot_status": ["stored", "skipped_unverified_redaction", "skipped_unplaced_line", "skipped_wrapped_name"],"tax_component": ["cgst", "sgst", "igst", "cess"],"time_precision": ["date", "minute"]
          }
        }
} as const
