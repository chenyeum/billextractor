import streamlit as st
from helpers import create_docs

def main():

    st.title("Water & Sewer Bill Extractor")

    # Upload multiple PDF files
    pdf_files = st.file_uploader(
        "Upload your water/sewer bill PDFs",
        type=["pdf"],
        accept_multiple_files=True
    )

    # Checkbox to enable/disable auto-renaming
    rename_enabled = st.checkbox(
        "Enable automatic PDF renaming (YYYY-MM.pdf)",
        value=False
    )

    # Process button
    if st.button("Process Files"):
        if not pdf_files:
            st.warning("Please upload at least one PDF file.")
            return

        # Call helpers.py to process files
        df = create_docs(pdf_files, rename_enabled)

        st.success("Processing complete!")
        st.dataframe(df)

        # Provide download option for CSV output
        st.download_button(
            "Download CSV",
            df.to_csv(index=False).encode("utf-8"),
            file_name="bill_summary.csv",
            mime="text/csv"
        )


if __name__ == "__main__":
    main()
